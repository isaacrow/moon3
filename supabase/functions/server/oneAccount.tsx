/**
 * One Moon account for the catalogue (readers) and Moon Studio (staff): the pure rules. The routes are in
 * oneAccountRoutes.tsx; the reader side keeps its tables (readers.tsx), the staff side its store (accountRoutes.tsx).
 *
 * A person signs in once, with an email (or a Moon Studio username) and one password, and gets:
 *   - a Moon Studio session, only when they have a Moon Studio account (staff rights stay as the Super Admin set them);
 *   - a catalogue session, always: the reader account joined to the staff account, made for them when they have none.
 * A reader account is joined to a staff account only when the same person is proven to hold both: the same
 * password works for both, or they are signed in to both at once. An email alone never joins them, since neither
 * side checks that an email belongs to whoever typed it, and a reader's loans and history stay private.
 * No imports: the tests run it in Node.
 */

export interface StaffSide { username: string; email: string }
export interface ReaderRow { id: string; email: string; staff_username: string | null }

export type ReaderPlan =
  | { kind: "use"; readerId: string }                 // the reader account already joined to this staff account
  | { kind: "join"; readerId: string }                // same email, not joined yet, and the password works for it
  | { kind: "create" }                                // no reader account with this email: make one, joined
  | { kind: "separate"; reason: "password" | "other-staff" }; // a reader account with this email that this person has not proven

/**
 * After a staff sign-in succeeds: which catalogue account goes with it.
 * `joined` is the reader row whose staff_username is this account; `sameEmail` the reader row with the staff
 * account's email; `passwordFitsSameEmail` whether the password just typed opens that row.
 */
export function readerPlan(staff: StaffSide, joined: ReaderRow | null, sameEmail: ReaderRow | null, passwordFitsSameEmail: boolean): ReaderPlan {
  if (joined) return { kind: "use", readerId: joined.id };
  if (!sameEmail) return { kind: "create" };
  if (sameEmail.staff_username && sameEmail.staff_username.toLowerCase() !== staff.username.toLowerCase()) {
    return { kind: "separate", reason: "other-staff" };
  }
  return passwordFitsSameEmail ? { kind: "join", readerId: sameEmail.id } : { kind: "separate", reason: "password" };
}

/**
 * After a reader sign-in succeeds (the staff sign-in did not): whether to join the reader account to the Moon Studio
 * account the browser is signed in to as well. Only when that staff account has the reader's email and is not
 * already joined to another reader account, and the reader account is not joined to someone else.
 */
export function joinWhileSignedIn(reader: ReaderRow, staffSignedIn: StaffSide | null, staffAlreadyJoined: boolean): boolean {
  if (!staffSignedIn || staffAlreadyJoined) return false;
  if (reader.staff_username) return false;
  return staffSignedIn.email.trim().toLowerCase() === reader.email.trim().toLowerCase();
}

/** The name a reader account made for a staff member starts with (they can change it in the catalogue). */
export function readerNameFor(staff: StaffSide): string {
  return staff.username.trim().slice(0, 120) || staff.email.split("@")[0].slice(0, 120);
}

/** A sign-up's Moon Studio part, when the person asked for one: username, library and invite code. */
export function readStaffPart(raw: any): { username: string; institution: string; inviteCode: string } | null {
  if (!raw || typeof raw !== "object") return null;
  return {
    username: String(raw.username || "").trim(),
    institution: String(raw.institution || "").trim(),
    inviteCode: String(raw.inviteCode || "").trim(),
  };
}

/** A profile photo the browser has already made small: a PNG, JPEG or WebP data address under about 75 KB. */
export const PHOTO_MAX_CHARS = 100_000;
export function cleanPhoto(raw: unknown): string | null {
  return typeof raw === "string" && raw.length <= PHOTO_MAX_CHARS && /^data:image\/(png|jpeg|webp);base64,[A-Za-z0-9+/]+=*$/.test(raw) ? raw : null;
}
