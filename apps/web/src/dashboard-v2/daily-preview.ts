import { z } from 'zod';

// Read-only boundary for jw_backend.daily.preview at af24692. This projection
// has no stable position/revision pair. Never derive one from a row or a URL.
const note = z
  .string()
  .trim()
  .nullish()
  .transform((text) =>
    !text ||
    /^(?:unknown|unk|n\/a|n\.?d\.?|non (?:disponibile|indicat[oa]|dichiarat[oa]|specificat[oa]|not[oa])|-)$/i.test(
      text,
    )
      ? null
      : text,
  );
const item = z
  .object({
    company: z.string().trim().min(1),
    title: z.string().trim().min(1),
    location: note,
    current_state: z.enum(['original', 'changed', 'closed']),
    score: z.number().min(0).max(100).nullish(),
    reason: note,
    salary: note,
    seniority: note,
    screening: note,
    growth: note,
  })
  .transform(
    ({ current_state, company, title, location, score, reason, salary, seniority, screening, growth }) => ({
      company,
      title,
      location,
      state: current_state,
      // Drop unverified fields, links and the entire assessment of a stale revision.
      assessment:
        current_state === 'original'
          ? { fit: score ?? null, reason, compensationText: salary, seniority, screening, growth }
          : null,
    }),
  );
const edition = z
  .object({
    day: z.iso.date(),
    partial: z.boolean(),
    new: z.array(item),
    saved: z.array(item),
    handled: z.number().int().nonnegative(),
    already_handled: z.array(item).optional(),
  })
  .refine((value) => !value.already_handled || value.handled === value.already_handled.length);

export type ReadOnlyDaily =
  | { kind: 'unavailable' | 'invalid' }
  | {
      kind: 'ready';
      day: string;
      partial: boolean;
      newItems: z.output<typeof item>[];
      saved: z.output<typeof item>[];
      handledCount: number;
      handledItems: z.output<typeof item>[] | null;
    };

export function readDailyPreview(input: unknown): ReadOnlyDaily {
  if (input === null) return { kind: 'unavailable' };
  const parsed = edition.safeParse(input);
  if (!parsed.success) return { kind: 'invalid' };
  const value = parsed.data;
  return {
    kind: 'ready',
    day: value.day,
    partial: value.partial,
    newItems: value.new,
    saved: value.saved,
    handledCount: value.handled,
    handledItems: value.already_handled ?? null,
  };
}
