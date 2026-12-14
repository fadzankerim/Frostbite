// Otkrivanje isteka sesije na klijentu. Server briše sesiju nakon 30 minuta neaktivnosti
// (SESSION_COOKIE_AGE) i tada vraća 403. API klijent javlja svaki 403 (osim CSRF grešaka),
// a SessionWatcher provjerava na serveru da li je sesija zaista istekla.

const listeners = new Set<() => void>();

export function notifyForbidden(): void {
  listeners.forEach((l) => l());
}

export function subscribeForbidden(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}
