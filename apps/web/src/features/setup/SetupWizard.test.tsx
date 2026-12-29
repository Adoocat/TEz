// Task 76: the setup wizard shows once per library and every step can be skipped.
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { App } from "@/app/App";
import { fakeBackend, readyPlatform } from "@/test/fakeBackend";

beforeEach(() => {
  localStorage.clear();
  window.location.hash = "#/library";
});

describe("the setup wizard", () => {
  it("walks through five steps that can all be skipped, then never shows again", async () => {
    const backend = fakeBackend({ setup_done: false });
    const first = render(<App platform={readyPlatform} fetch={backend.fetch} />);

    const wizard = await screen.findByRole("dialog", { name: "Language and theme" });
    expect(wizard).toHaveTextContent("step 1 of 5");
    const titles = [
      "Your email for the search sources",
      "API keys",
      "GROBID",
      "TEz on this computer",
    ];
    for (const title of titles) {
      await userEvent.click(
        within(screen.getByRole("dialog")).getByRole("button", { name: "Next" }),
      );
      expect(screen.getByRole("dialog", { name: title })).toBeInTheDocument();
    }
    // A browser (tez serve) has no installer additions; the desktop app lists them.
    expect(screen.getByRole("dialog")).toHaveTextContent("Running in a browser");
    expect(backend.settings.setup_done).toBe(false);

    await userEvent.click(screen.getByRole("button", { name: "Done" }));

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    expect(backend.settings.setup_done).toBe(true);
    // Nothing was filled in: skipping saves nothing else.
    expect(backend.settings.sources_email).toBeNull();

    first.unmount();
    render(<App platform={readyPlatform} fetch={backend.fetch} />);
    await screen.findAllByRole("navigation");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("saves what is filled in on the way, through the same fields as Settings", async () => {
    const backend = fakeBackend({ setup_done: false });
    render(<App platform={readyPlatform} fetch={backend.fetch} />);
    await screen.findByRole("dialog", { name: "Language and theme" });
    await userEvent.click(screen.getByRole("button", { name: "Next" }));

    const dialog = screen.getByRole("dialog", { name: "Your email for the search sources" });
    await userEvent.type(within(dialog).getByRole("textbox"), "me@uni.edu.tr{Enter}");

    await waitFor(() => {
      expect(backend.settings.sources_email).toBe("me@uni.edu.tr");
    });
  });

  it("can be skipped as a whole from any step", async () => {
    const backend = fakeBackend({ setup_done: false });
    render(<App platform={readyPlatform} fetch={backend.fetch} />);
    await screen.findByRole("dialog", { name: "Language and theme" });
    await userEvent.click(screen.getByRole("button", { name: "Next" }));

    await userEvent.click(screen.getByRole("button", { name: "Skip setup" }));

    await waitFor(() => {
      expect(backend.settings.setup_done).toBe(true);
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("speaks Turkish", async () => {
    localStorage.setItem("tez.language", "tr");
    const backend = fakeBackend({ setup_done: false, language: "tr" });
    render(<App platform={readyPlatform} fetch={backend.fetch} />);

    expect(await screen.findByRole("dialog", { name: "Dil ve tema" })).toHaveTextContent(
      "adım 1 / 5",
    );
    expect(screen.getByRole("button", { name: "Kurulumu atla" })).toBeInTheDocument();
  });
});
