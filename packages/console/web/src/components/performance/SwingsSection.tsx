import type { ModuleExcursionsResult, PerformanceModuleId, TradingMode } from "@console/shared";
import { useModuleExcursions } from "../../lib/api";
import { useSeen } from "../../lib/useSeen";
import { CardWait } from "../CardWait";
import { Card } from "../DataTable";
import { Section } from "../Section";
import { ExcursionsCard } from "./ExcursionsCard";
import { MaeNetCard } from "./PerformanceViews";

const QUESTION = "How far did positions swing?";

/** The swings cards' places while their read is on its way, at about the height they take. */
export function SwingsWait({ failed = false }: { failed?: boolean }) {
  if (failed) {
    return (
      <Section concept="risk" question={QUESTION}>
        <Card title="excursions (MAE / MFE)" isError>
          <p className="muted">could not read the excursions.</p>
        </Card>
      </Section>
    );
  }
  return (
    <Section concept="risk" question={QUESTION}>
      <Card title="excursions (MAE / MFE)">
        <CardWait shape="chart" height="30rem" />
      </Card>
      <Card title="worst open loss against net">
        <CardWait shape="chart" height="22rem" />
      </Card>
    </Section>
  );
}

/**
 * The performance slide's swings cards, read and drawn once scrolled to: with every arm, MEIC's are a dot
 * per position twice over (~48,000 elements), which held the whole page back as it opened.
 */
export function SwingsSection({ module, mode, arm }: { module: PerformanceModuleId; mode: TradingMode; arm: string | null }) {
  const [ref, seen] = useSeen<HTMLDivElement>();
  const { data, isError, dataUpdatedAt } = useModuleExcursions(module, mode, arm, seen);
  return (
    <div ref={ref}>
      {data === undefined ? (
        <SwingsWait failed={isError} />
      ) : (
        <SwingsCards module={module} data={data} arm={arm} updatedAt={dataUpdatedAt} />
      )}
    </div>
  );
}

function SwingsCards({
  module,
  data,
  arm,
  updatedAt,
}: {
  module: PerformanceModuleId;
  data: ModuleExcursionsResult;
  arm: string | null;
  updatedAt: number;
}) {
  if (!data.excursions.ok) return null;
  return (
    <Section concept="risk" question={QUESTION}>
      <ExcursionsCard excursions={data.excursions} arm={arm} />
      {data.maeNet !== undefined && (
        <Card title="worst open loss against net" collapseKey={`performance-${module}-mae-net`} updatedAt={updatedAt}>
          <MaeNetCard maeNet={data.maeNet} tag={arm} />
        </Card>
      )}
    </Section>
  );
}
