/** 古いチャンクの参照による再読み込みはセッションで一度だけにする。 */
export function installPreloadRecovery(reload = () => window.location.reload()) {
  const recover = (event: Event) => {
    try {
      const key = "chunk-reload-at";
      if (sessionStorage.getItem(key)) return;
      sessionStorage.setItem(key, String(Date.now()));
      event.preventDefault();
      reload();
    } catch {
      // ストレージが使えなければ地図のエラー表示に任せる。
    }
  };
  window.addEventListener("vite:preloadError", recover);
  return () => window.removeEventListener("vite:preloadError", recover);
}
