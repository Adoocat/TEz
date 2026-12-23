// The library list's filters (design 4.3: year, reading status, tag, PDF; Task 69 adds the
// date added and retractions, and saves a set of them as a smart collection). They run on the
// loaded rows: a library holds a few thousand papers, so this is instant. Text search is the
// backend's (FTS); its hits arrive as ids and narrow the rows like any other filter.
import type { LibraryPaperRow, ReadingStatus, SmartFilter } from "./api";
import { hasPublicationType, type PublicationType } from "./publicationType";

export type PdfFilter = "any" | "has" | "none";

export interface LibraryFilters {
  yearFrom: number | null;
  yearTo: number | null;
  reading: ReadingStatus | null;
  tagId: string | null;
  pdf: PdfFilter;
  type: PublicationType | null;
  /** Added to the library in the last so many days. */
  addedWithinDays: number | null;
  /** Only papers flagged as retracted or under an expression of concern. */
  retractedOnly: boolean;
}

export const addedWithinChoices = [7, 30, 90, 365] as const;

export const noLibraryFilters: LibraryFilters = {
  yearFrom: null,
  yearTo: null,
  reading: null,
  tagId: null,
  pdf: "any",
  type: null,
  addedWithinDays: null,
  retractedOnly: false,
};

export function isFiltered(filters: LibraryFilters): boolean {
  return (
    filters.yearFrom !== null ||
    filters.yearTo !== null ||
    filters.reading !== null ||
    filters.tagId !== null ||
    filters.pdf !== "any" ||
    filters.type !== null ||
    filters.addedWithinDays !== null ||
    filters.retractedOnly
  );
}

/**
 * Rows that pass the filters. With `hits` (search results, best first), only those rows,
 * in that order.
 */
export function applyFilters(
  rows: LibraryPaperRow[],
  filters: LibraryFilters,
  hits: string[] | null,
  now: Date = new Date(),
): LibraryPaperRow[] {
  const since =
    filters.addedWithinDays === null
      ? null
      : now.getTime() - filters.addedWithinDays * 24 * 60 * 60 * 1000;
  const keep = (row: LibraryPaperRow) =>
    (filters.yearFrom === null || (row.year !== null && row.year >= filters.yearFrom)) &&
    (filters.yearTo === null || (row.year !== null && row.year <= filters.yearTo)) &&
    (filters.reading === null || row.reading_status === filters.reading) &&
    (filters.tagId === null || row.tag_ids.includes(filters.tagId)) &&
    (filters.pdf === "any" || (filters.pdf === "has") === (row.pdf !== "none")) &&
    (filters.type === null || hasPublicationType(row, filters.type)) &&
    (since === null || (row.added_at !== null && Date.parse(row.added_at) >= since)) &&
    (!filters.retractedOnly || row.retraction_status !== "none");
  if (hits === null) return rows.filter(keep);
  const byId = new Map(rows.map((row) => [row.id, row]));
  return hits.flatMap((id) => {
    const row = byId.get(id);
    return row && keep(row) ? [row] : [];
  });
}

/** The filters as a smart collection keeps them (the backend's filter, version 1). */
export function toSmartFilter(filters: LibraryFilters): SmartFilter {
  return {
    year_from: filters.yearFrom,
    year_to: filters.yearTo,
    reading_status: filters.reading,
    tag_id: filters.tagId,
    pdf: filters.pdf,
    publication_type: filters.type,
    added_within_days: filters.addedWithinDays,
    retracted_only: filters.retractedOnly,
  };
}
