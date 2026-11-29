import { AnimatePresence, motion } from "framer-motion";
import type { EnergyBudget, ReplayFrame, StrategyDescriptor } from "@shared/contracts";
import { Panel } from "@/components/primitives/Panel";
import { buildDecisionStages, type Tone } from "@/lib/energy";
import { formatPercent, formatValue } from "@/lib/format";

interface DecisionEnginePanelProps {
  frame: ReplayFrame;
  strategy: StrategyDescriptor;
  budget: EnergyBudget;
}

const TONE_CLASS: Record<Tone, string> = {
  good: "text-accent",
  warn: "text-caution",
  bad: "text-critical",
  neutral: "text-ink",
};

const MODE_CLASS: Record<ReplayFrame["mode"], string> = {
  PUSH: "text-accent border-accent/40 bg-accent/10",
  LIFT_COAST: "text-caution border-caution/40 bg-caution/10",
  ENERGY_CRITICAL: "text-critical border-critical/40 bg-critical/10",
};

const VERDICT_CLASS: Record<ReplayFrame["finishVerdict"], string> = {
  PUSH: "text-accent",
  HOLD: "text-ink",
  SAVE: "text-caution",
  CRITICAL: "text-critical",
};

/**
 * The centrepiece: why the cue is in the state it is in.
 *
 * The chain is deliberately short enough to read in one glance and ordered the
 * way an engineer would explain it: deviation, projection, correction, action.
 */
export function DecisionEnginePanel({ frame, strategy, budget }: DecisionEnginePanelProps) {
  const stages = buildDecisionStages(frame, strategy, budget);
  const modeLabel = frame.mode.replace("_", " ");

  return (
    <Panel
      title="Decision engine"
      action={
        <span
          className={`border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-[0.16em] ${MODE_CLASS[frame.mode]}`}
        >
          {modeLabel}
        </span>
      }
    >
      <div className="mb-2 flex items-center justify-between gap-3 border-b border-line pb-2 text-[10px] uppercase tracking-[0.1em] text-ink-faint">
        <span>
          Finish verdict{" "}
          <span className={`font-semibold ${VERDICT_CLASS[frame.finishVerdict]}`}>
            {frame.finishVerdict}
          </span>
        </span>
        <span>
          {frame.canFinish ? "Can finish" : "Cannot finish"} · target budget left{" "}
          <span className="tabular text-ink">{formatValue(frame.remainingBudgetKwh, 2, " kWh")}</span>
        </span>
      </div>
      <div className="grid grid-cols-1 gap-2 md:grid-cols-[1fr_auto_1fr_auto_1fr_auto_1fr] md:items-stretch md:gap-1.5">
        {stages.map((stage, index) => (
          <div key={stage.key} className="contents">
            <motion.div
              layout
              className="min-w-0 border border-line bg-surface px-3 py-2.5"
              initial={{ opacity: 0, y: 4 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.25, delay: index * 0.03 }}
            >
              <div className="eyebrow text-[9px]">{stage.label}</div>
              <AnimatePresence mode="popLayout" initial={false}>
                <motion.div
                  key={stage.value}
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -6 }}
                  transition={{ duration: 0.22 }}
                  className={`mt-1 break-words font-mono text-[13px] leading-snug xl:text-[15px] ${TONE_CLASS[stage.tone]}`}
                >
                  {stage.value}
                </motion.div>
              </AnimatePresence>
              <div className="mt-1 break-words text-[10px] leading-snug text-ink-faint">{stage.hint}</div>
            </motion.div>
            {index < stages.length - 1 && (
              <div className="hidden items-center justify-center px-0.5 text-ink-faint md:flex" aria-hidden>
                <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
                  <path d="M2 6h7M6.5 3l3 3-3 3" stroke="currentColor" strokeWidth="1.2" />
                </svg>
              </div>
            )}
          </div>
        ))}
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-line pt-2.5">
        <span className="eyebrow shrink-0">Engineer's note</span>
        <p className="min-w-0 flex-1 font-mono text-[11px] leading-relaxed text-ink">{frame.reason}</p>
        <div className="flex items-center gap-3 text-[10px] uppercase tracking-[0.08em] text-ink-faint">
          <span>
            confidence at cursor <span className="tabular text-ink">{formatPercent(frame.confidencePct, 0)}</span>
          </span>
          <span>
            cue compliance to date{" "}
            <span className="tabular text-ink">
              {frame.cuesEvaluated > 0
                ? `${formatPercent(frame.compliancePct ?? 0, 0)} (${frame.cuesAnswered}/${frame.cuesEvaluated} evaluated)`
                : frame.cuesIssued > 0 ? "pending response window" : "N/A — no cues issued"}
            </span>
          </span>
        </div>
      </div>

      {/* The explanation: why the strategy changed, what to do, what it buys. */}
      <div className="mt-3 grid gap-3 border-t border-line pt-3 md:grid-cols-[1.35fr_1fr]">
        <div className="min-w-0">
          <div className="eyebrow">Why</div>
          <p className="mt-1 font-mono text-[11px] leading-relaxed text-ink">{frame.explainCause}</p>
          <p className="mt-1.5 font-mono text-[11px] leading-relaxed text-ink-muted">
            {frame.explainAction}
          </p>
        </div>
        <div className="grid grid-cols-2 gap-x-3 gap-y-2">
          <Figure
            label="Expected recovery"
            value={formatValue(frame.expectedRecoveryKwh, 3, " kWh")}
            tone={frame.expectedRecoveryKwh > 0 ? "text-accent" : "text-ink-faint"}
          />
          <Figure
            label="Expected time loss"
            value={formatValue(frame.expectedTimeLossS, 2, " s")}
            tone={frame.expectedTimeLossS > 0 ? "text-caution" : "text-ink-faint"}
          />
          <Figure
            label="Learned lift offset"
            value={formatValue(frame.learnedBiasM, 0, " m")}
            tone={Math.abs(frame.learnedBiasM) >= 1 ? "text-data" : "text-ink-faint"}
          />
          <Figure
            label="This lap vs plan"
            value={formatValue(frame.lapDeltaKwh, 3, " kWh")}
            tone={frame.lapDeltaKwh > 0.012 ? "text-caution" : "text-accent"}
          />
          <div className="col-span-2 border-t border-line/70 pt-1.5">
            <div className="eyebrow text-[9px]">Confidence at cursor</div>
            <p className="mt-0.5 text-[10px] leading-snug text-ink-muted">{frame.confidenceReason}</p>
          </div>
        </div>
      </div>
    </Panel>
  );
}

function Figure({ label, value, tone }: { label: string; value: string; tone: string }) {
  return (
    <div>
      <div className="eyebrow text-[9px]">{label}</div>
      <div className={`tabular mt-0.5 text-[13px] ${tone}`}>{value}</div>
    </div>
  );
}
