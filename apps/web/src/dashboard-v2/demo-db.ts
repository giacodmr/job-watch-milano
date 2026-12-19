// One private demo document per browser origin. A reducer must be synchronous
// and immutable: returning the same object is the explicit no-write path.
type Change<T, R> = (current: T) => { next: T; result: R };
export type Database<T> = {
  read(): Promise<T>;
  update<R>(change: Change<T, R>): Promise<R>;
  close(): void;
};

const name = 'job-watch:demo:3';
const store = 'demo';
const key = 'snapshot';

export async function openDatabase<T>(seed: () => T, validate: (value: unknown) => T): Promise<Database<T>> {
  const db = await new Promise<IDBDatabase>((resolve, reject) => {
    const request = indexedDB.open(name, 1);
    let blocked = false;
    request.onblocked = () => {
      blocked = true;
      reject(new Error('Chiudi le altre schede della demo e riprova.'));
    };
    request.onupgradeneeded = () => {
      if (blocked) request.transaction?.abort();
      else request.result.createObjectStore(store);
    };
    request.onerror = () => reject(request.error);
    request.onsuccess = () => {
      if (blocked) request.result.close();
      else resolve(request.result);
    };
  });
  db.onversionchange = () => db.close();

  // Read, validate, and replace within one transaction. Other tabs must see
  // the latest committed version before deciding whether their change is valid.
  function transact<R>(mode: 'readonly' | 'readwrite', change: Change<T, R>, initialize = false): Promise<R> {
    return new Promise((resolve, reject) => {
      const tx = db.transaction(store, mode, { durability: 'strict' });
      const records = tx.objectStore(store);
      // A present but invalid value (even undefined) must never be treated as missing.
      const request = records.getAll(key, 1);
      let result: R;
      let failure: unknown;
      tx.oncomplete = () => resolve(result);
      tx.onabort = () => reject(failure ?? tx.error ?? new Error('Modifica non salvata.'));
      request.onsuccess = () => {
        try {
          const missing = request.result.length === 0;
          if (missing && !initialize) throw new Error('Archivio della demo non disponibile.');
          const current = validate(missing ? structuredClone(seed()) : request.result[0]);
          const outcome = change(current);
          if (missing || outcome.next !== current) records.put(validate(outcome.next), key);
          result = outcome.result;
        } catch (error) {
          failure = error;
          tx.abort();
        }
      };
    });
  }

  try {
    await transact('readwrite', (current) => ({ next: current, result: undefined }), true);
  } catch (error) {
    db.close();
    throw error;
  }
  return {
    read: () => transact('readonly', (current) => ({ next: current, result: current })),
    update: (change) => transact('readwrite', change),
    close: () => db.close(),
  };
}

// Explicit temporary mode only. A durable transaction failure must never
// silently move the caller to a second, diverging copy of the demo.
export function memoryDatabase<T>(seed: () => T, validate: (value: unknown) => T): Database<T> {
  let snapshot = structuredClone(validate(structuredClone(seed())));
  let closed = false;
  function read() {
    if (closed) throw new Error('Archivio della demo chiuso.');
    return validate(structuredClone(snapshot));
  }
  return {
    read: async () => read(),
    async update(change) {
      const current = read();
      const { next, result } = change(current);
      if (next !== current) snapshot = structuredClone(validate(next));
      return result;
    },
    close: () => {
      closed = true;
    },
  };
}
