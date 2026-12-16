import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { MemoryDemo } from "./memory-demo";

describe("synthetic Hindsight demo identity", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("requires identity confirmation before requesting a meeting brief", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    render(<MemoryDemo />);

    await userEvent.click(screen.getByRole("button", { name: "2. Prepare next meeting" }));

    expect(screen.getByRole("alert")).toHaveTextContent("Confirm the customer and company");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("clears identity confirmation after customer details change", async () => {
    render(<MemoryDemo />);
    const identity = screen.getByRole("checkbox", { name: /I confirmed this transcript/ });
    await userEvent.click(identity);
    expect(identity).toBeChecked();

    fireEvent.change(screen.getByLabelText("Customer name"), { target: { value: "Different synthetic customer" } });

    expect(identity).not.toBeChecked();
  });

  it("retains synthetic data under the explicitly confirmed identity", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ status: "retained" }) });
    vi.stubGlobal("fetch", fetchMock);
    render(<MemoryDemo />);
    await userEvent.click(screen.getByRole("checkbox", { name: /I confirmed this transcript/ }));
    await userEvent.click(screen.getByRole("button", { name: "1. Remember conversation" }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    expect(fetchMock.mock.calls[0][0]).toContain("/api/v1/demo/conversations");
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toMatchObject({
      customer_name: "Alex Morgan",
      company: "TechNova",
    });
    expect(await screen.findByRole("status")).toHaveTextContent("Conversation retained in Hindsight");
  });
});
