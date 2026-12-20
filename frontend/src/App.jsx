import { Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import AccountPage from "./pages/AccountPage";
import AccountsPage from "./pages/AccountsPage";
import DeadlinePage from "./pages/DeadlinePage";
import ExtensionsPage from "./pages/ExtensionsPage";
import HomePage from "./pages/HomePage";
import LoginPage from "./pages/LoginPage";
import NotFoundPage from "./pages/NotFoundPage";
import NoveltyAlertsPage from "./pages/NoveltyAlertsPage";
import ResearchProfilePage from "./pages/ResearchProfilePage";
import SupervisorSuggestPage from "./pages/SupervisorSuggestPage";
import ProposalPage from "./pages/ProposalPage";
import ReviewPage from "./pages/ReviewPage";
import { DeletionRequestsPage, RestartRequestsPage } from "./pages/RequestsPage";
import ThesesPage from "./pages/ThesesPage";
import ThesisPage from "./pages/ThesisPage";
import AllocationPage from "./pages/AllocationPage";
import ExpenseBudgetPage from "./pages/ExpenseBudgetPage";
import ExpensesPage from "./pages/ExpensesPage";
import MeetingsPage from "./pages/MeetingsPage";
import TeammatesPage from "./pages/TeammatesPage";
import WorkLogPage from "./pages/WorkLogPage";
import RubricsPage from "./pages/RubricsPage";

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      {/* Pages that need a logged-in user go inside Layout. */}
      <Route element={<Layout />}>
        <Route path="/" element={<HomePage />} />
        <Route path="/thesis" element={<ThesisPage />} />
        <Route path="/theses" element={<ThesesPage />} />
        <Route path="/proposal" element={<ProposalPage />} />
        <Route path="/review" element={<ReviewPage />} />
        <Route path="/meetings" element={<MeetingsPage />} />
        <Route path="/work-log" element={<WorkLogPage />} />
        <Route path="/rubrics" element={<RubricsPage />} />
        <Route path="/allocation" element={<AllocationPage />} />
        <Route path="/novelty" element={<NoveltyAlertsPage />} />
        <Route path="/suggestions" element={<SupervisorSuggestPage />} />
        <Route path="/research-profile" element={<ResearchProfilePage />} />
        <Route path="/expenses" element={<ExpensesPage />} />
        <Route path="/expense-budget" element={<ExpenseBudgetPage />} />
        <Route path="/deadlines" element={<DeadlinePage />} />
        <Route path="/extensions" element={<ExtensionsPage />} />
        <Route path="/accounts" element={<AccountsPage />} />
        <Route path="/deletion-requests" element={<DeletionRequestsPage />} />
        <Route path="/restart-requests" element={<RestartRequestsPage />} />
        <Route path="/account" element={<AccountPage />} />
        <Route path="*" element={<NotFoundPage />} />
        <Route path="/teammates" element={<TeammatesPage />} />
      </Route>
    </Routes>
  );
}
