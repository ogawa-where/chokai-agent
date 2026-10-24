import { useLang } from "../lib/i18n";
import { BeechThinking } from "./BeechThinking";

export function TopScreen({ onRegister, onLogin }: {
  onRegister: () => void;
  onLogin: () => void;
}) {
  const { lang, setLang, t } = useLang();
  return (
    <div className="top-screen" data-testid="top-screen">
      <div className="top-column">
        <header className="top-header">
          <div className="top-languages" role="group" aria-label={t("chat.language")}>
            {(["ja", "en"] as const).map((l) => (
              <button key={l} type="button" aria-pressed={lang === l} onClick={() => setLang(l)}>
                {t(l === "ja" ? "top.ja" : "top.en")}
              </button>
            ))}
          </div>
        </header>
        <main>
          <section className="top-intro" aria-labelledby="top-title">
            <div className="top-hero">
              <div className="top-tree"><BeechThinking status="done" size="md" reducedMotion /></div>
              <h1 id="top-title">{t("app.name")}</h1>
              <svg aria-hidden="true" viewBox="0 0 300 34" className="empty-ridge" fill="none">
                <path d="M1 31 L35 29 L60 26 L82 23 L103 18 L121 15 L138 8 L148 10 L158 3 L166 7 L175 6 L188 15 L207 19 L227 24 L251 27 L278 29 L299 31" stroke="var(--primary)" strokeWidth="1.2" />
              </svg>
              <p className="top-lead">{t("top.lead")}</p>
              <div className="top-actions">
                <button type="button" className="top-start" onClick={onRegister}>{t("top.start")}</button>
                <button type="button" className="top-login" onClick={onLogin}>{t("top.login")}</button>
              </div>
            </div>
            <section className="top-example" aria-labelledby="top-example-title">
              <h2 id="top-example-title">{t("top.example")}</h2>
              <p className="bubble-user">{t("top.user")}</p>
              <p className="bubble-assistant">{t("top.assistant")}</p>
            </section>
          </section>
          <section className="top-features" aria-labelledby="top-features-title">
            <h2 id="top-features-title">{t("top.features")}</h2>
            <dl>
              {(["talk", "plan", "map"] as const).map((feature) => (
                <div key={feature}>
                  <dt>{t(`top.${feature}`)}</dt>
                  <dd>{t(`top.${feature}_body`)}</dd>
                </div>
              ))}
            </dl>
          </section>
        </main>
        <footer className="top-footer">
          <p>{t("top.research")}</p>
          <p>{t("chat.disclaimer")}</p>
        </footer>
      </div>
    </div>
  );
}
