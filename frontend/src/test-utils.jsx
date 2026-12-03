import { render } from "@testing-library/react";
import { MemoryRouter, Outlet, Route, Routes } from "react-router-dom";

// Renders a page inside the router with Layout's outlet context, as the app does.
export function renderPage(page, user = { role: "student" }) {
  return render(
    <MemoryRouter>
      <Routes>
        <Route element={<Outlet context={{ user, counts: {}, refreshCounts: () => {} }} />}>
          <Route path="/" element={page} />
        </Route>
      </Routes>
    </MemoryRouter>,
  );
}

export const version = (over = {}) => ({
  id: 1, version_no: 1, phase: "P1", is_latest: true, title: "Thesis title", abstract: "Abstract",
  original_filename: "p.pdf", size_label: "1 KB", created_at: "2026-11-01T10:00:00Z", download_path: "/x",
  review_status: "pending", review_status_label: "Awaiting review", review_note: null, reviewed_at: null, threads: [], ...over,
});
