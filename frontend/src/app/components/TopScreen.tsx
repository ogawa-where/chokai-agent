import { useLang } from "../lib/i18n";
import { topAreas, topPhotos } from "../lib/topContent";
import { BeechThinking } from "./BeechThinking";

export function TopScreen({
  onRegister,
  onLogin,
}: {
  onRegister: () => void;
  onLogin: () => void;
}) {
  const { lang, setLang, t } = useLang();
  const actions = () => (
    <div className="top-actions">
      <button type="button" className="top-start" onClick={onRegister}>
        {t("top.start")}
      </button>
      <button type="button" className="top-login" onClick={onLogin}>
        {t("top.login")}
      </button>
    </div>
  );
  const area = (item: (typeof topAreas)[number], featured = false) => (
    <article key={item.id} className={`top-area${featured ? " top-area-feature" : ""}`}>
      <img
        src={item.photo.src}
        width={item.photo.width}
        height={item.photo.height}
        alt={t(item.alt)}
        loading="lazy"
        decoding="async"
      />
      <div className="top-area-copy">
        <h3>{t(item.name)}</h3>
        <p>{t(item.body)}</p>
        <ul>
          {t(item.acts)
            .split("|")
            .map((act) => (
              <li key={act}>{act}</li>
            ))}
        </ul>
      </div>
    </article>
  );
  return (
    <div className="top-screen" data-testid="top-screen">
      <main>
        <section className="top-hero top-photo-band" aria-labelledby="top-title">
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
          <div className="top-scrim" aria-hidden="true" />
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
            <p className="top-lead">{t("top.lead")}</p>
            {actions()}
          </div>
          <p className="top-caption">{t("top.hero_caption")}</p>
        </section>

        <section
          className="top-column top-section top-example"
          aria-labelledby="top-example-title"
        >
          <h2 id="top-example-title">{t("top.example")}</h2>
          <div className="top-conversation">
            <p className="bubble-user">{t("top.user")}</p>
            <p className="bubble-assistant">{t("top.assistant")}</p>
            <p className="bubble-user">{t("top.user2")}</p>
            <div className="top-plan">
              <h3>{t("top.plan_example")}</h3>
              <ol>
                {(["9:30", "10:45", "13:00"] as const).map((time, i) => (
                  <li key={time}>
                    <span className="top-time">{time}</span>
                    <span>
                      {t(
                        (["top.plan_row1", "top.plan_row2", "top.plan_row3"] as const)[i],
                      )}
                    </span>
                  </li>
                ))}
              </ol>
            </div>
          </div>
        </section>

        <section
          className="top-column top-section top-areas"
          aria-labelledby="top-areas-title"
        >
          <h2 id="top-areas-title">{t("top.areas")}</h2>
          <p className="top-section-lead">{t("top.areas_lead")}</p>
          <div className="top-area-layout">
            {area(topAreas[0], true)}
            <div
              className="top-area-scroller"
              tabIndex={0}
              role="region"
              aria-label={t("top.areas")}
            >
              {topAreas.slice(1).map((item) => area(item))}
            </div>
          </div>
        </section>

        <section className="top-column top-section" aria-labelledby="top-seasons-title">
          <h2 id="top-seasons-title">{t("top.seasons")}</h2>
          <dl className="top-seasons">
            {(["spring", "summer", "autumn", "winter"] as const).map((season) => (
              <div key={season}>
                <dt>{t(`top.season_${season}_name`)}</dt>
                <dd>{t(`top.season_${season}`)}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section
          className="top-column top-section top-features"
          aria-labelledby="top-features-title"
        >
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

        <section className="top-closing top-photo-band" aria-labelledby="top-cta-title">
          <picture>
            <img
              className="top-background"
              src={topPhotos.winter.src}
              srcSet={topPhotos.winter.srcSet}
              sizes="(min-width: 1128px) 1080px, 100vw"
              width={topPhotos.winter.width}
              height={topPhotos.winter.height}
              loading="lazy"
              decoding="async"
              alt={t("top.winter_alt")}
            />
          </picture>
          <div className="top-scrim" aria-hidden="true" />
          <div className="top-closing-content">
            <h2 id="top-cta-title">{t("top.cta")}</h2>
            {actions()}
          </div>
          <p className="top-caption">{t("top.cta_caption")}</p>
        </section>
      </main>
      <footer className="top-column top-footer">
        <p>{t("top.research")}</p>
        <p>{t("chat.disclaimer")}</p>
        <h2>{t("top.credits")}</h2>
        <p>{t("top.credits_note")}</p>
        <ul className="top-credits">
          {Object.entries(topPhotos).map(([id, photo]) => (
            <li key={id}>
              {t(photo.subject)} — {photo.author} ·{" "}
              <a href={photo.licenseUrl} target="_blank" rel="noopener noreferrer">
                {photo.license}
              </a>
              {" · "}
              <a href={photo.commonsPage} target="_blank" rel="noopener noreferrer">
                Wikimedia Commons
              </a>
            </li>
          ))}
        </ul>
      </footer>
    </div>
  );
}
