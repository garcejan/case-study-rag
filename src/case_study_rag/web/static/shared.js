// Opening hours as text, the same on both pages.

const dateFormat = new Intl.DateTimeFormat("cs", { weekday: "short", day: "numeric", month: "numeric", timeZone: "UTC" });

export const today = () => new Date().toLocaleDateString("sv", { timeZone: "Europe/Prague" });

/** "2026-12-31" becomes "čt 31. 12.", or "Dnes". */
export const dayName = date => (date === today() ? "Dnes" : dateFormat.format(new Date(date)));

const time = value => value.slice(0, 5).replace(/^0/, "");

/** "9:00–21:00" or "zavřeno". */
export const hours = day => (day.opens ? `${time(day.opens)}–${time(day.closes)}` : "zavřeno");
