// 地図をタップして地点を選んでいる間の案内（取り消しつき）。
export function RoutePickHint({
  en,
  fieldName,
  onCancel,
}: {
  en: boolean;
  fieldName: string;
  onCancel: () => void;
}): JSX.Element {
  return (
    <p className="route-pick-hint" role="status">
      {en ? `Tap the map to select ${fieldName.toLowerCase()}` : `地図をタップして${fieldName}を選んでください`}{" "}
      <button className="route-button" onClick={onCancel}>
        {en ? "Cancel" : "取り消し"}
      </button>
    </p>
  );
}

// 「出発地と同じ」のスイッチ。
export function RouteSameSwitch({
  checked,
  en,
  onChange,
}: {
  checked: boolean;
  en: boolean;
  onChange: (checked: boolean) => void;
}): JSX.Element {
  return (
    <label className="route-choice">
      <input type="checkbox" role="switch" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      {en ? "Same as start" : "出発地と同じ"}
    </label>
  );
}
