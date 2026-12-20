// Display info for each tool; which tools a user gets comes from the API (user.tools).
// Nav and dashboard both read this, so a new tool is added here only.
const BOOK = <><path d="M4 19.5V5a2 2 0 0 1 2-2h12v16H6a2 2 0 0 0-2 2.5" /><path d="M8 7h6M8 11h4" /></>;

export const TOOLS = {
  thesis: {
    to: "/thesis", title: "Thesis group", text: "Form your group of 3 to 5, answer invitations, choose your supervisor and see your phase.", icon: BOOK,
  },
  theses: {
    to: "/theses", title: "Theses", text: "Supervision requests, your thesis groups, every proposal version and delete decisions.", icon: BOOK,
  },
  proposal: {
    to: "/proposal", title: "Proposal", text: "Upload a new version and see your past submissions.",
    icon: <><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" /><path d="M14 3v5h5M12 18v-6M9 15l3-3 3 3" /></>,
  },
  review: {
    to: "/review", title: "Proposal review", text: "Section comments and replies, and the supervisor's decision on the latest version.",
    icon: <><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" /><path d="M8 9h8M8 13h5" /></>,
  },
  deadlines: {
    to: "/deadlines", title: "Deadlines", text: "P1, P2 and P3 due dates, grace time and countdowns.",
    icon: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>,
  },
  extensions: {
    to: "/extensions", title: "Deadline extensions", text: "Ask for more time on a phase deadline; the supervisor gives an opinion and the coordinator decides.",
    icon: <><circle cx="12" cy="13" r="8" /><path d="M12 9v4l2 2M9 2h6M19 5l1.5 1.5" /></>,
  },
  meetings: {
    to: "/meetings", title: "Meetings", text: "Meeting notes, who came and the tasks agreed in each meeting.",
    icon: <><rect x="3" y="5" width="18" height="16" rx="2" /><path d="M16 3v4M8 3v4M3 10h18" /></>,
  },
  work_log: {
    to: "/work-log", title: "Work log", text: "Weekly hours and what each member worked on. Flags members who go quiet.",
    icon: <><path d="M4 20h4L19 9l-4-4L4 16z" /><path d="M13.5 6.5l4 4" /></>,
  },
  rubrics: {
    to: "/rubrics", title: "Marking rubrics", text: "What P1, P2 and P3 are marked on, and the weight of each criterion.",
    icon: <><rect x="5" y="4" width="14" height="17" rx="2" /><path d="M9 4h6v3H9zM9 13l2 2 4-4" /></>,
  },
  suggestions: {
    to: "/suggestions", title: "Find a supervisor", text: "Describe a topic and see supervisors with room whose research is closest.",
    icon: <><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5M11 8v6M8 11h6" /></>,
  },
  research_profile: {
    to: "/research-profile", title: "Research profile", text: "List what you research so groups can find you when they look for a supervisor.",
    icon: <><path d="M4 19.5V5a2 2 0 0 1 2-2h12v16H6a2 2 0 0 0-2 2" /><path d="M9 8h6M9 12h4" /></>,
  },
  novelty: {
    to: "/novelty", title: "Novelty alerts", text: "New papers close to a thesis topic, found by the weekly check.",
    // Sparkle, not a bell: the bell is the notifications button.
    icon: <><path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z" /><path d="M19 15v4M17 17h4" /></>,
  },
  allocation: {
    to: "/allocation", title: "Supervisor allocation", text: "Set how many groups a supervisor takes and place groups nobody could take.",
    icon: <><circle cx="6" cy="6" r="3" /><circle cx="18" cy="6" r="3" /><circle cx="12" cy="18" r="3" /><path d="M8.5 7.5 11 15.5M15.5 7.5 13 15.5" /></>,
  },
  expenses: {
    to: "/expenses", title: "Expenses", text: "Thesis costs with receipts, the budget cap and supervisor approval.",
    icon: <><rect x="3" y="6" width="18" height="13" rx="2" /><path d="M3 10h18M7 15h3" /></>,
  },
  expense_budget: {
    to: "/expense-budget", title: "Expense budget", text: "Set the budget cap every thesis group works to.",
    icon: <><circle cx="12" cy="12" r="9" /><path d="M14.5 9.5c-.5-1-1.5-1.5-2.5-1.5-1.5 0-2.5.8-2.5 2s1 1.7 2.5 2 2.5.8 2.5 2-1 2-2.5 2c-1 0-2-.5-2.5-1.5M12 6.5v1.5M12 16v1.5" /></>,
  },
  accounts: {
    to: "/accounts", title: "Accounts", text: "View every account and delete one if needed.",
    icon: <><circle cx="9" cy="8" r="4" /><path d="M2 21a7 7 0 0 1 14 0M17 4a4 4 0 0 1 0 8M22 21a7 7 0 0 0-4-6.3" /></>,
  },
  deletion_requests: {
    to: "/deletion-requests", title: "Deletion requests", text: "Account deletion requests with reasons: approve or reject, or cancel an approved one before it runs.",
    icon: <><circle cx="9" cy="8" r="4" /><path d="M2 21a7 7 0 0 1 14 0M16 10l5 5M21 10l-5 5" /></>,
  },
  restart_requests: {
    to: "/restart-requests", title: "Restart requests", text: "Frozen students who asked to start again at P1.",
    icon: <><path d="M3 12a9 9 0 1 0 3-6.7L3 8" /><path d="M3 3v5h5" /></>,
  },
  account: {
    to: "/account", title: "Account", text: "Your account details, and asking to delete your account.",
    icon: <><circle cx="12" cy="8" r="4" /><path d="M4 21a8 8 0 0 1 16 0" /></>,
  },
  teammates: {
    to: "/teammates", title: "Find teammates", text: "Search students without a group by interests and skills.",
    icon: <><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></>,
  },
};

// How the sidebar and dashboard group the tools a user has. "account" sits in the sidebar footer instead;
// a tool listed in no section shows under "More", so a new tool never goes missing.
const SECTIONS = [
  ["Thesis", ["thesis", "theses", "proposal", "review", "deadlines", "extensions", "meetings", "work_log", "rubrics", "expenses"]],
  ["Team and research", ["teammates", "suggestions", "research_profile", "novelty"]],
  ["Administration", ["accounts", "deletion_requests", "restart_requests", "allocation", "expense_budget"]],
];

export function sectionsFor(tools) {
  const listed = SECTIONS.flatMap(([, keys]) => keys);
  const more = tools.filter((k) => k !== "account" && !listed.includes(k));
  return [...SECTIONS, ["More", more]]
    .map(([label, keys]) => [label, keys.filter((k) => tools.includes(k))])
    .filter(([, keys]) => keys.length);
}
