import {
  commandSchema,
  contract,
  dailySchema,
  requestSchema,
  responseSchema,
  type Channel,
  type Command,
  type Daily,
  type Receipt,
  type State,
  type Transport,
} from '../../shared/dashboard-v2';

type Outcome =
  | { kind: 'confirmed' | 'superseded'; receipt: Receipt; state: State }
  | { kind: 'unknown' }
  | { kind: 'rejected'; code: string };

// The transport binds the authenticated channel. No channel or personal notes
// travel in a decision. A transport failure never triggers a second write.
export function client(send: Transport, channel: Channel) {
  async function daily(day: string): Promise<Daily> {
    const request = requestSchema.safeParse({ contract, kind: 'daily', day });
    if (!request.success) throw new Error('Data non valida');
    const result = responseSchema.safeParse(await send(request.data));
    if (!result.success || result.data.kind !== 'daily' || result.data.day !== day)
      throw new Error('Edizione non disponibile o incoerente');

    // Keep the exact numbering shown to the user even after another Daily arrives.
    const view = result.data;
    for (const row of view.items) {
      if (row.assessment) Object.freeze(row.assessment);
      Object.freeze(row);
    }
    Object.freeze(view.items);
    return Object.freeze(view);
  }

  function prepare(
    view: Daily,
    ordinal: number,
    operation: string,
    action: Command['action'],
    confirmed?: boolean,
  ): Command {
    const parsed = dailySchema.safeParse(view);
    if (!parsed.success || !Number.isSafeInteger(ordinal) || ordinal < 1)
      throw new Error('Riferimento Daily non valido');
    const row = parsed.data.items[ordinal - 1];
    if (!row || row.lifecycle !== 'original') throw new Error('Posizione non disponibile');
    if (row.decision !== 'open' && !(row.decision === 'saved' && action === 'record_application'))
      throw new Error('Transizione non consentita');
    if (action === 'record_application' && confirmed !== true)
      throw new Error('Conferma esplicita di candidatura già inviata necessaria');

    const command = commandSchema.safeParse({
      contract,
      kind: 'decide',
      operation,
      day: parsed.data.day,
      id: row.id,
      revision: row.revision,
      version: row.version,
      action,
      ...(action === 'record_application' ? { confirmed } : {}),
    });
    if (!command.success) throw new Error('Comando non valido');
    return Object.freeze(command.data);
  }

  async function resolve(input: Command, lookup: boolean): Promise<Outcome> {
    const parsed = commandSchema.safeParse(input);
    if (!parsed.success) return { kind: 'rejected', code: 'invalid' };
    const command = parsed.data;
    const { operation, day, id, revision, version, action } = command;
    try {
      const result = responseSchema.safeParse(
        await send(lookup ? { contract, kind: 'receipt', operation } : command),
      );
      if (!result.success) return { kind: 'unknown' };
      const response = result.data;
      if (
        response.kind === 'error' &&
        !lookup &&
        response.code !== 'unavailable' &&
        response.code !== 'inconsistent'
      )
        return { kind: 'rejected', code: response.code };
      if (response.kind !== 'receipt') return { kind: 'unknown' };

      const { receipt } = response;
      if (
        receipt.channel !== channel ||
        receipt.operation !== operation ||
        receipt.day !== day ||
        receipt.id !== id ||
        receipt.revision !== revision ||
        receipt.version !== version + 1 ||
        receipt.action !== action ||
        receipt.decision !== (action === 'save' ? 'saved' : 'applied')
      )
        return { kind: 'unknown' };

      // A receipt attests the past. Re-read before describing the current decision.
      const current = responseSchema.safeParse(await send({ contract, kind: 'state', day, id }));
      if (!current.success || current.data.kind !== 'state' || current.data.day !== day)
        return { kind: 'unknown' };
      const { state } = current.data;
      if (
        state.id !== id ||
        state.revision !== revision ||
        state.version < receipt.version ||
        (state.version === receipt.version && state.decision !== receipt.decision)
      )
        return { kind: 'unknown' };
      return { kind: state.version > receipt.version ? 'superseded' : 'confirmed', receipt, state };
    } catch {
      return { kind: 'unknown' };
    }
  }

  return {
    daily,
    prepare,
    submit: (command: Command) => resolve(command, false),
    recover: (command: Command) => resolve(command, true),
  };
}
