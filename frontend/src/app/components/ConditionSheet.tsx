// 条件（日付・出発地・体力など）を1項目ずつ直す下からのシート
import { useLang } from "../lib/i18n";
import type { PlanAction, PlanPayload } from "../lib/plan";
import { BottomSheet } from "./BottomSheet";
import { ConditionForm, type ConditionKind } from "./ConditionForm";
export type { ConditionKind } from "./ConditionForm";

export function ConditionSheet(props: {
  pending?: { key: string; value: string | number | boolean | string[] }[];
  kind: ConditionKind;
  plan: PlanPayload;
  disabled: boolean;
  onClose: () => void;
  onAction: (action: PlanAction) => void;
}) {
  const { t } = useLang();
  return (
    <BottomSheet open title={t(`conditions.${props.kind}`)} onClose={props.onClose}>
      <ConditionForm {...props} />
    </BottomSheet>
  );
}
