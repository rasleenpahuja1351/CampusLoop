/** Where to send someone for a party in a given status. */
export function partyHref(id: string, status: string): string {
  switch (status) {
    case "planning":
      return `/party/new/?id=${id}`;
    case "inviting":
    case "picking":
      return `/party/invite/?id=${id}`;
    default:
      return `/party/bill/?id=${id}`;
  }
}
