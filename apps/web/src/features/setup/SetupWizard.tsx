// The setup wizard (design 4.1, Task 76). Shown once per library, over the app, until it is
// finished or skipped; every step can be skipped. Its fields are the Settings page's own, so
// they check and save the same way (API keys go to the OS keyring, never the library: rule 7).
import { Dialog } from "radix-ui";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useBackend } from "@/app/backend";
import { Button } from "@/components/ui/button";
import { useSettings, useUpdateSettings } from "@/features/settings/api";
import {
  EmailField,
  GeneralSection,
  GrobidField,
  SecretList,
} from "@/features/settings/SettingsPage";

const STEPS = ["appearance", "email", "keys", "grobid", "system"] as const;
type Step = (typeof STEPS)[number];

/** Opens the wizard when this library has not been set up yet. */
export function SetupWizard() {
  const settings = useSettings();
  // `=== false`: an unknown answer (still loading, an older backend) never opens it.
  if (settings.data?.setup_done !== false) return null;
  return (
    <Wizard email={settings.data.sources_email ?? ""} grobid={settings.data.grobid_url ?? ""} />
  );
}

function Wizard({ email, grobid }: { email: string; grobid: string }) {
  const { t } = useTranslation();
  const update = useUpdateSettings();
  const [index, setIndex] = useState(0);
  const step: Step = STEPS[index] ?? "appearance";
  const last = index === STEPS.length - 1;
  const finish = () => {
    update.mutate({ setup_done: true });
  };

  return (
    <Dialog.Root
      open
      onOpenChange={(open) => {
        if (!open) finish();
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-[var(--z-dialog)] bg-fg/30" />
        <Dialog.Content
          aria-describedby={undefined}
          className="fixed top-1/2 left-1/2 z-[var(--z-dialog)] flex max-h-[90vh] w-[min(40rem,92vw)] -translate-x-1/2 -translate-y-1/2 flex-col gap-4 overflow-auto rounded-lg border border-line bg-canvas p-6 shadow-popover"
        >
          <header className="space-y-1">
            <p className="text-meta text-fg-muted">
              {t("setup.progress", { step: index + 1, total: STEPS.length })}
            </p>
            <Dialog.Title className="text-h2 text-fg">
              {t(`setup.steps.${step}.title`)}
            </Dialog.Title>
            <p className="text-ui text-fg-muted">{t(`setup.steps.${step}.help`)}</p>
          </header>

          <ol className="flex gap-1" aria-hidden>
            {STEPS.map((name, i) => (
              <li
                key={name}
                className={`h-1 flex-1 rounded-full ${i <= index ? "bg-primary" : "bg-line"}`}
              />
            ))}
          </ol>

          <div className="space-y-3">
            {step === "appearance" && <GeneralSection />}
            {step === "email" && <EmailField initial={email} />}
            {step === "keys" && <SecretList />}
            {step === "grobid" && <GrobidField initial={grobid} />}
            {step === "system" && <SystemStep />}
          </div>

          <footer className="flex items-center gap-2 border-t border-line pt-4">
            <Button variant="ghost" onClick={finish}>
              {t("setup.skipAll")}
            </Button>
            <span className="flex-1" />
            {index > 0 && (
              <Button
                onClick={() => {
                  setIndex(index - 1);
                }}
              >
                {t("setup.back")}
              </Button>
            )}
            {last ? (
              <Button variant="primary" onClick={finish}>
                {t("setup.finish")}
              </Button>
            ) : (
              <Button
                variant="primary"
                onClick={() => {
                  setIndex(index + 1);
                }}
              >
                {t("setup.next")}
              </Button>
            )}
          </footer>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

/** What the installer set up, and how to use it; there is nothing to set here. */
function SystemStep() {
  const { t } = useTranslation();
  const { platform } = useBackend();
  const desktop = platform.kind === "tauri";
  const items = desktop ? (["command", "openWith", "links"] as const) : (["browser"] as const);
  return (
    <ul className="space-y-2 text-ui text-fg">
      {items.map((item) => (
        <li key={item} className="rounded-lg border border-line bg-raised p-3">
          <p className="font-medium">{t(`setup.system.${item}.title`)}</p>
          <p className="text-meta text-fg-muted">{t(`setup.system.${item}.help`)}</p>
        </li>
      ))}
    </ul>
  );
}
