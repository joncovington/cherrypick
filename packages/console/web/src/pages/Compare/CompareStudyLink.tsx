import { Link } from "react-router-dom";
import type { StudyCompare } from "@console/shared";
import { useBridged } from "../../lib/bridged";
import { useBacktestResultsOn } from "../../lib/backtestResults";

/** The query Compare › studies lists every study with, shared so the links ask once. */
export const STUDY_COMPARE_LIST_KEY = ["study-compare-list"] as const;

export function compareHref(study: string): string {
  return `/compare/studies?s=${encodeURIComponent(study)}`;
}

/**
 * "compare" beside a study (its Report tab and its lightbox): a link to Compare › studies with the
 * study picked. Shown only while the results gate is open and the study can be compared (it has rows
 * beside its result); otherwise nothing, so a closed gate names no licensed tab.
 */
export function CompareStudyLink({ study }: { study: string }) {
  const on = useBacktestResultsOn();
  const list = useBridged<StudyCompare>(STUDY_COMPARE_LIST_KEY, "/api/compare/studies", 300_000, on);
  const comparable = list.data?.ok === true && list.data.data?.studies.some((s) => s.study === study && s.comparable) === true;
  if (!on || !comparable) return null;
  return (
    <Link to={compareHref(study)} className="study-dialog-link" title="Set this study beside others, window by window">
      compare
    </Link>
  );
}
