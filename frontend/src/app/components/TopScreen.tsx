import { useLang } from "../lib/i18n";
import { topPhotos } from "../lib/topContent";
import { BeechThinking } from "./BeechThinking";

export function TopScreen({
  onRegister,
  onLogin,
}: {
  onRegister: () => void;
  onLogin: () => void;
}) {
  const { lang, setLang, t } = useLang();
  return (
    <div className="top-screen" data-testid="top-screen">
      <main className="top-app">
        <section className="top-hero" aria-labelledby="top-title">
          <picture>
            <img
              className="top-background"
              src={topPhotos.kisakata.src}
              srcSet={topPhotos.kisakata.srcSet}
              sizes="100vw"
              width={topPhotos.kisakata.width}
              height={topPhotos.kisakata.height}
              fetchPriority="high"
              decoding="async"
              alt={t("top.hero_alt")}
            />
          </picture>
          <header className="top-header">
            <div className="top-languages" role="group" aria-label={t("chat.language")}>
              {(["ja", "en"] as const).map((l) => (
                <button
                  key={l}
                  type="button"
                  aria-pressed={lang === l}
                  onClick={() => setLang(l)}
                >
                  {t(l === "ja" ? "top.ja" : "top.en")}
                </button>
              ))}
            </div>
          </header>
          <div className="top-hero-content">
            <div className="top-tree">
              <BeechThinking status="done" size="xs" reducedMotion />
            </div>
            <h1 id="top-title">{t("app.name")}</h1>
          </div>
          <p className="top-caption">{t("top.hero_caption")}</p>
        </section>

        <div className="top-controls">
          <p className="top-lead">{t("top.lead")}</p>
          <div className="top-actions">
            <button type="button" className="top-start" onClick={onRegister}>
              {t("top.start")}
            </button>
            <button type="button" className="top-login" onClick={onLogin}>
              {t("top.login")}
            </button>
          </div>
          <footer className="top-footer">
            <p>{t("top.research")}</p>
            <p className="top-credit">
              {topPhotos.kisakata.author} ·{" "}
              <a
                href={topPhotos.kisakata.licenseUrl}
                target="_blank"
                rel="noopener noreferrer"
              >
                {topPhotos.kisakata.license}
              </a>
              {" · "}
              <a
                href={topPhotos.kisakata.commonsPage}
                target="_blank"
                rel="noopener noreferrer"
              >
                Commons
              </a>
            </p>
          </footer>
        </div>
      </main>
    </div>
  );
}
