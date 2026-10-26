import { useEffect, useRef } from "react";

/** シートの履歴を一つだけ積み、通常の閉じ方でも自分の分だけ戻す。 */
export function useBackToClose(onClose: () => void) {
  const callback = useRef(onClose);
  callback.current = onClose;
  useEffect(() => {
    const token = crypto.randomUUID();
    let closed = false;
    history.pushState({ ...history.state, planSheet: true, planSheetToken: token }, "");
    const pop = () => {
      if (closed) return;
      closed = true;
      callback.current();
    };
    window.addEventListener("popstate", pop);
    return () => {
      window.removeEventListener("popstate", pop);
      if (!closed && history.state?.planSheetToken === token) {
        closed = true;
        history.back();
      }
    };
  }, []);
}
