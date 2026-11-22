/** The rider app answers on book.* hosts, and under /ride on any other host. */
export function isRiderApp(): boolean {
  return location.hostname.startsWith("book.") || location.pathname === "/ride" || location.pathname.startsWith("/ride/");
}
