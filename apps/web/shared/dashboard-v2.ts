import { z } from 'zod';

// A single private workspace. Authentication and channel binding belong to
// the transport. Neither an owner nor a channel can be asserted by a command.
export const contract = 'jw.dashboard/1' as const;
const envelope = { contract: z.literal(contract) };
const day = z.iso.date();
const opaque = (max: number) =>
  z
    .string()
    .min(1)
    .max(max)
    .regex(/^[^\u0000-\u001f\u007f]+$/)
    .refine((s) => s.trim() === s);
const id = opaque(1500);
const revision = opaque(200);
const version = z.number().int().nonnegative();
const channel = z.enum(['chat', 'dashboard']);
const operation = z
  .string()
  .min(1)
  .max(128)
  .regex(/^[a-zA-Z0-9._:-]+$/);
const reference = { day, id, revision, version, operation };
const decide = { ...envelope, kind: z.literal('decide'), ...reference };

export const commandSchema = z.discriminatedUnion('action', [
  z.strictObject({ ...decide, action: z.literal('save') }),
  z.strictObject({ ...decide, action: z.literal('record_application'), confirmed: z.literal(true) }),
]);
export const requestSchema = z.union([
  commandSchema,
  z.strictObject({ ...envelope, kind: z.literal('daily'), day }),
  z.strictObject({ ...envelope, kind: z.literal('receipt'), operation }),
  z.strictObject({ ...envelope, kind: z.literal('state'), day, id }),
]);

const stateFields = {
  id,
  revision,
  version,
  decision: z.enum(['open', 'saved', 'applied', 'handled']),
  lifecycle: z.enum(['original', 'changed', 'closed']),
};
// An explicit restore in the simulator can reopen an item with history.
// An untouched item (version zero) must still be open.
const validVersion = (s: { decision: string; version: number }) => s.version > 0 || s.decision === 'open';
export const stateSchema = z.strictObject(stateFields).refine(validVersion);
const note = (size: number) => z.string().trim().min(1).max(size).nullable();
const assessment = z.strictObject({
  fit: z.number().min(0).max(100).nullable(),
  reason: note(500),
  compensationText: note(280),
  seniority: note(280),
  screening: note(280),
  growth: note(280),
});
export const rowSchema = z
  .strictObject({
    ...stateFields,
    company: opaque(180),
    title: opaque(350),
    location: note(300),
    assessment: assessment.nullable(),
  })
  .refine(validVersion)
  .refine((row) => (row.lifecycle === 'original') === (row.assessment !== null));
export const dailySchema = z
  .strictObject({
    ...envelope,
    kind: z.literal('daily'),
    day,
    partial: z.boolean(),
    items: z.array(rowSchema),
  })
  .refine(({ items }) => new Set(items.map((item) => item.id)).size === items.length);

export const receiptSchema = z
  .strictObject({
    ...reference,
    version: version.positive(),
    channel,
    action: z.enum(['save', 'record_application']),
    decision: z.enum(['saved', 'applied']),
  })
  .refine((r) => r.decision === (r.action === 'save' ? 'saved' : 'applied'));
export const errorCode = z.enum([
  'invalid',
  'forbidden',
  'unavailable',
  'inconsistent',
  'not_found',
  'revision_conflict',
  'version_conflict',
  'operation_conflict',
  'invalid_transition',
  'closed',
]);
export const responseSchema = z.discriminatedUnion('kind', [
  dailySchema,
  z.strictObject({ ...envelope, kind: z.literal('state'), day, state: stateSchema }),
  z.strictObject({ ...envelope, kind: z.literal('receipt'), receipt: receiptSchema, replayed: z.boolean() }),
  z.strictObject({ ...envelope, kind: z.literal('error'), code: errorCode }),
]);
export type Channel = z.infer<typeof channel>;
export type Command = z.infer<typeof commandSchema>;
export type State = z.infer<typeof stateSchema>;
export type Row = z.infer<typeof rowSchema>;
export type Daily = z.infer<typeof dailySchema>;
export type Receipt = z.infer<typeof receiptSchema>;
export type Request = z.infer<typeof requestSchema>;
export type Response = z.infer<typeof responseSchema>;
export type Transport = (input: Request) => Promise<unknown>;

// Internal fields from the frozen selection are explicitly projected. Never
// expose canonical_url, evidence, document handles or arbitrary attributes.
export const dailyNote = z
  .string()
  .trim()
  .nullish()
  .transform((s) =>
    !s ||
    /^(?:unknown|unk|n\/[ad]|n\.?d\.?|non (?:disponibile|indicat[oa]|dichiarat[oa]|specificat[oa]|not[oa])|-)$/i.test(
      s,
    )
      ? null
      : s,
  );
const sourceInfo = z.object({ company: z.string().trim(), title: z.string().trim(), location: dailyNote });
const sourceAssessment = z.object({
  score: z.number().min(0).max(100).nullish(),
  reason: dailyNote,
  salary: dailyNote,
  seniority: dailyNote,
  screening: dailyNote,
  growth: dailyNote,
});
export function projectItem(info: unknown, analysis: unknown, state: State): Row | null {
  const parsed = sourceInfo.safeParse(info);
  if (!parsed.success) return null;
  let current: Row['assessment'] = null;
  if (state.lifecycle === 'original') {
    const result = sourceAssessment.safeParse(analysis);
    if (!result.success) return null;
    const { score, reason, salary, seniority, screening, growth } = result.data;
    current = { fit: score ?? null, reason, compensationText: salary, seniority, screening, growth };
  }
  const row = rowSchema.safeParse({ ...state, ...parsed.data, assessment: current });
  return row.success ? row.data : null;
}
