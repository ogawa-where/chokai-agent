// Leaflet の実体。UMD（CJS）なので、バンドラによって名前空間の下に default が付く。両方を受ける。
import * as LeafletNS from "leaflet";

export const L: typeof LeafletNS = (LeafletNS as unknown as { default?: typeof LeafletNS }).default ?? LeafletNS;
