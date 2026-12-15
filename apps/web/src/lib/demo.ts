import type {
  Approval,
  AuditEvent,
  CallSession,
  CallTrigger,
  ConnectionsResponse,
  CreateCallTriggerInput,
  Device,
  GatewayHealth,
  MemoryItem,
  RemoteSession,
  RiskTier,
  Stage,
  SystemStatus,
  Task,
  TaskExplanation,
  TaskStep,
  WhyAnswer,
} from "./api";

const KILL_PHRASES = ["stop everything", "vioris stop", "emergency stop", "abort all"];
const DEMO_PIN = "1234";

interface DemoCallState extends CallSession {
  items: Array<{ kind: string; title: string; detail: string; from?: string; id?: string }>;
  spoken: boolean;
  ended: boolean;
}

interface DemoState {
  tasks: Task[];
  approvals: Approval[];
  stages: Stage[];
  events: AuditEvent[];
  memories: MemoryItem[];
  devices: Device[];
  calls: DemoCallState[];
  triggers: CallTrigger[];
  remoteSession: RemoteSession | null;
  remoteLog: string[];
  lastHash: string;
  seq: number;
}

function nowIso(offsetMs = 0): string {
  return new Date(Date.now() + offsetMs).toISOString();
}

function nextId(state: DemoState, prefix: string): string {
  state.seq += 1;
  return `${prefix}_demo_${state.seq.toString(36).padStart(4, "0")}`;
}

function hashHex(input: string): string {
  let h1 = 0x811c9dc5;
  let h2 = 0x9e3779b9;
  for (let i = 0; i < input.length; i += 1) {
    const c = input.charCodeAt(i);
    h1 = Math.imul(h1 ^ c, 0x01000193);
    h2 = Math.imul(h2 ^ (c + i), 0x85ebca6b);
  }
  const part = (n: number) => (n >>> 0).toString(16).padStart(8, "0");
  return `${part(h1)}${part(h2)}${part(h1 ^ h2)}${part(~h1 ^ (h2 << 3))}`;
}

function appendEvent(
  state: DemoState,
  event: { task_id?: string | null; actor: string; action: string; detail: Record<string, unknown>; created_at?: string },
): AuditEvent {
  const created_at = event.created_at ?? nowIso();
  const prev_hash = state.lastHash;
  const hash = hashHex(`${prev_hash}|${event.task_id ?? ""}|${event.actor}|${event.action}|${JSON.stringify(event.detail)}|${created_at}`);
  state.lastHash = hash;
  const record: AuditEvent = {
    event_id: nextId(state, "evt"),
    task_id: event.task_id ?? null,
    actor: event.actor,
    action: event.action,
    detail: event.detail,
    prev_hash,
    hash,
    created_at,
  };
  state.events.unshift(record);
  return record;
}

const SAMPLE_MAIL = [
  { id: "msg_101", from: "Prof. Nair", subject: "Capstone review slot moved to 16:30", snippet: "Please bring the architecture slide and audit log export." },
  { id: "msg_102", from: "GitHub", subject: "[udbhavnc7/VIORIS] CI checks passed", snippet: "All 41 unit and integration suites completed in 18s." },
];

const SAMPLE_CALENDAR = [
  { time: "14:00", title: "Data Science Lab Sync", location: "Room 304" },
  { time: "16:30", title: "Capstone Architecture Review", location: "Seminar Hall B" },
];

const SAMPLE_WHATSAPP = [
  { from: "Disha", text: "Hey, are we still on for coffee at 5?" },
  { from: "Aarav", text: "Pushed the latest Flutter build notes." },
];

const SAMPLE_CONTACTS = [
  { name: "Disha", relationship: "friend", alias: "Disha", phone: "+91-98xxx-xx210", preferred_channel: "whatsapp" },
  { name: "Mom", relationship: "mother", alias: "Maa", phone: "+91-98xxx-xx104", preferred_channel: "whatsapp" },
  { name: "Aarav", relationship: "teammate", alias: "Aarav", phone: "+91-98xxx-xx319", preferred_channel: "whatsapp" },
];

function createInitialState(): DemoState {
  const state: DemoState = {
    tasks: [],
    approvals: [],
    stages: [],
    events: [],
    memories: [],
    devices: [],
    calls: [],
    triggers: [],
    remoteSession: null,
    remoteLog: [],
    lastHash: "00000000000000000000000000000000",
    seq: 10,
  };

  const t1Id = "task_demo_brief_01";
  const t1Steps: TaskStep[] = [
    {
      step_id: "step_demo_01",
      agent: "connectors",
      tool: "gmail.read_unread",
      risk_level: "observe",
      status: "completed",
      error: null,
      result: { demo: true, unread_count: 2, messages: SAMPLE_MAIL },
      reasoning: "Daily briefing gathers unread inbox highlights using read-only Observe access.",
      alternatives: [{ tool: "gmail.send_reply", reason: "Rejected: briefing is read-only and never sends mail.", rejected: true }],
      created_at: nowIso(-22 * 60_000),
    },
    {
      step_id: "step_demo_02",
      agent: "connectors",
      tool: "calendar.read_upcoming",
      risk_level: "observe",
      status: "completed",
      error: null,
      result: { demo: true, window: "next_24h", events: SAMPLE_CALENDAR },
      reasoning: "Checked upcoming calendar schedule to surface time-sensitive commitments.",
      alternatives: [],
      created_at: nowIso(-21 * 60_000),
    },
    {
      step_id: "step_demo_03",
      agent: "connectors",
      tool: "whatsapp.read_digest",
      risk_level: "observe",
      status: "completed",
      error: null,
      result: { demo: true, conversations: SAMPLE_WHATSAPP },
      reasoning: "Included recent WhatsApp messages via Observe-tier digest without marking read or replying.",
      alternatives: [],
      created_at: nowIso(-20 * 60_000),
    },
  ];
  state.tasks.push({
    task_id: t1Id,
    request: "Brief me",
    status: "completed",
    risk_level: "observe",
    steps: t1Steps,
    created_at: nowIso(-22 * 60_000),
    updated_at: nowIso(-20 * 60_000),
  });

  const t2Id = "task_demo_msg_02";
  const t2Step1: TaskStep = {
    step_id: "step_demo_04",
    agent: "connectors",
    tool: "contacts.search",
    risk_level: "observe",
    status: "completed",
    error: null,
    result: { demo: true, matches: [SAMPLE_CONTACTS[0]] },
    reasoning: "Resolved 'Disha' to a single contact before preparing any outbound message.",
    alternatives: [],
    created_at: nowIso(-4 * 60_000),
  };
  const t2Step2: TaskStep = {
    step_id: "step_demo_05",
    agent: "orchestrator",
    tool: "system.send_message",
    risk_level: "execute",
    status: "waiting_approval",
    error: null,
    result: null,
    reasoning: "Sending a message is externally visible (Execute tier) and must pause with an exact diff card.",
    alternatives: [{ tool: "whatsapp.read_digest", reason: "Rejected: user requested sending, not reading.", rejected: true }],
    created_at: nowIso(-4 * 60_000),
  };
  state.tasks.unshift({
    task_id: t2Id,
    request: "Send a message to Disha saying I'll be 10 mins late",
    status: "waiting_approval",
    risk_level: "execute",
    steps: [t2Step1, t2Step2],
    created_at: nowIso(-4 * 60_000),
    updated_at: nowIso(-4 * 60_000),
  });

  state.approvals.push({
    approval_id: "apr_demo_msg_01",
    task_id: t2Id,
    step_id: t2Step2.step_id,
    tool: "system.send_message",
    risk_level: "execute",
    status: "pending",
    diff_card: {
      recipient: "Disha",
      recipient_identity: "+91-98xxx-xx210",
      channel: "whatsapp (demo)",
      content: "I'll be 10 mins late",
    },
    created_at: nowIso(-4 * 60_000),
  });

  // Seed hash-chained audit events chronologically.
  appendEvent(state, {
    task_id: t1Id,
    actor: "gateway",
    action: "command_received",
    detail: { request: "Brief me" },
    created_at: nowIso(-22 * 60_000),
  });
  for (const step of t1Steps) {
    appendEvent(state, {
      task_id: t1Id,
      actor: "planner",
      action: "planned_step",
      detail: { tool: step.tool, step: step.step_id, risk: step.risk_level },
      created_at: step.created_at,
    });
    appendEvent(state, {
      task_id: t1Id,
      actor: "task_runner",
      action: "executed",
      detail: { tool: step.tool, step: step.step_id },
      created_at: step.created_at,
    });
    appendEvent(state, {
      task_id: t1Id,
      actor: "verifier",
      action: "verified",
      detail: { tool: step.tool, step: step.step_id, demo: true },
      created_at: step.created_at,
    });
  }
  appendEvent(state, {
    task_id: t1Id,
    actor: "task_runner",
    action: "command_completed",
    detail: { status: "completed" },
    created_at: nowIso(-20 * 60_000),
  });

  appendEvent(state, {
    task_id: t2Id,
    actor: "gateway",
    action: "command_received",
    detail: { request: "Send a message to Disha saying I'll be 10 mins late" },
    created_at: nowIso(-4 * 60_000),
  });
  appendEvent(state, {
    task_id: t2Id,
    actor: "task_runner",
    action: "verified",
    detail: { tool: "contacts.search", step: t2Step1.step_id },
    created_at: nowIso(-4 * 60_000),
  });
  appendEvent(state, {
    task_id: t2Id,
    actor: "permission_engine",
    action: "requested_approval",
    detail: { tool: "system.send_message", step: t2Step2.step_id, approval: "apr_demo_msg_01", risk: "execute" },
    created_at: nowIso(-4 * 60_000),
  });

  state.memories = [
    {
      memory_id: "mem_demo_01",
      category: "preferences",
      content: "Keep morning briefings short and prioritize calendar changes over newsletters.",
      source: "user",
      confidence: 1,
      user_opted_in: true,
      created_at: nowIso(-3 * 86_400_000),
      updated_at: nowIso(-3 * 86_400_000),
    },
    {
      memory_id: "mem_demo_02",
      category: "people",
      content: "Disha is a close friend; prefer WhatsApp for quick updates.",
      source: "user",
      confidence: 0.95,
      user_opted_in: true,
      created_at: nowIso(-2 * 86_400_000),
      updated_at: nowIso(-2 * 86_400_000),
    },
    {
      memory_id: "mem_demo_03",
      category: "projects",
      content: "VIORIS v1 keeps risk classification static in the permission registry, never LLM-assigned.",
      source: "session",
      confidence: 1,
      user_opted_in: true,
      created_at: nowIso(-86_400_000),
      updated_at: nowIso(-86_400_000),
    },
    {
      memory_id: "mem_demo_04",
      category: "routines",
      content: "Evening check-in trigger at 19:00 for unread messages and next-day schedule.",
      source: "user",
      confidence: 0.9,
      user_opted_in: true,
      created_at: nowIso(-12 * 3600_000),
      updated_at: nowIso(-12 * 3600_000),
    },
  ];

  state.devices = [
    {
      device_id: "dev_demo_browser",
      name: "Browser demo",
      created_at: nowIso(-25 * 60_000),
      revoked: false,
      kind: "browser",
    },
    {
      device_id: "dev_demo_phone",
      name: "Pixel 8 (Tailscale sample)",
      created_at: nowIso(-2 * 86_400_000),
      revoked: false,
      kind: "phone",
    },
  ];

  state.triggers = [
    {
      trigger_id: "trg_demo_evening",
      kind: "time",
      label: "Evening briefing check-in",
      at: "19:00",
      match: "",
      enabled: true,
      one_shot: false,
      created_at: nowIso(-86_400_000),
      last_fired_at: null,
      fired_task_ids: [],
    },
  ];

  return state;
}

let state: DemoState = createInitialState();

function syncStages(): void {
  const now = Date.now();
  for (const stage of state.stages) {
    if (stage.status === "staged") {
      const created = new Date(stage.created_at).getTime();
      if (now >= created + stage.execute_after_seconds * 1000) {
        stage.status = "executed";
        const task = state.tasks.find((item) => item.task_id === stage.task_id);
        const step = task?.steps.find((item) => item.step_id === stage.step_id);
        if (step && task) {
          step.status = "completed";
          step.result = { demo: true, status: "executed_in_sandbox", note: "Simulated Critical step executed after countdown; undo available while window is open." };
          task.status = "completed";
          task.updated_at = nowIso();
          appendEvent(state, {
            task_id: task.task_id,
            actor: "task_runner",
            action: "executed",
            detail: { tool: step.tool, step: step.step_id, stage: stage.stage_id },
          });
          appendEvent(state, {
            task_id: task.task_id,
            actor: "verifier",
            action: "verified",
            detail: { tool: step.tool, step: step.step_id, demo: true },
          });
        }
      }
    }
  }
}

function highestRisk(steps: TaskStep[]): RiskTier | null {
  const order: RiskTier[] = ["observe", "prepare", "execute", "critical"];
  let best = -1;
  for (const step of steps) {
    best = Math.max(best, order.indexOf(step.risk_level));
  }
  return best >= 0 ? order[best] : null;
}

function makeStep(
  tool: string,
  risk_level: RiskTier,
  reasoning: string,
  status: TaskStep["status"] = "completed",
  result: unknown = null,
  alternatives: TaskStep["alternatives"] = [],
): TaskStep {
  return {
    step_id: nextId(state, "step"),
    agent: tool.startsWith("computer.") ? "computer" : tool.startsWith("system.") ? "orchestrator" : "connectors",
    tool,
    risk_level,
    status,
    error: null,
    result,
    reasoning,
    alternatives,
    created_at: nowIso(),
  };
}

function planDemoRequest(request: string): {
  steps: TaskStep[];
  pendingApproval?: { step: TaskStep; diff_card: Record<string, unknown> };
  blockedTools?: string[];
} {
  const q = request.toLowerCase();

  if (q.includes("time") || q.includes("clock") || q.includes("date")) {
    const now = new Date();
    return {
      steps: [
        makeStep(
          "system.get_time",
          "observe",
          "Clock queries map directly to the local read-only system time tool.",
          "completed",
          { local_time: now.toLocaleTimeString(), local_date: now.toDateString(), iso: now.toISOString() },
        ),
      ],
    };
  }

  if (q.includes("brief")) {
    return {
      steps: [
        makeStep("gmail.read_unread", "observe", "Read unread mail as part of the daily briefing.", "completed", {
          demo: true,
          unread_count: SAMPLE_MAIL.length,
          messages: SAMPLE_MAIL,
        }),
        makeStep("calendar.read_upcoming", "observe", "Read upcoming 24h calendar events.", "completed", {
          demo: true,
          events: SAMPLE_CALENDAR,
        }),
        makeStep("whatsapp.read_digest", "observe", "Read recent WhatsApp digest without replying.", "completed", {
          demo: true,
          conversations: SAMPLE_WHATSAPP,
        }),
      ],
    };
  }

  if (q.includes("calendar") || q.includes("schedule") || q.includes("24 hours")) {
    return {
      steps: [
        makeStep("calendar.read_upcoming", "observe", "Requested schedule information maps to read-only calendar.read_upcoming.", "completed", {
          demo: true,
          events: SAMPLE_CALENDAR,
        }),
      ],
    };
  }

  if (q.includes("unread") || q.includes("mail") || q.includes("gmail")) {
    return {
      steps: [
        makeStep("gmail.read_unread", "observe", "Mail query runs Observe-tier gmail.read_unread with sample payloads.", "completed", {
          demo: true,
          unread_count: SAMPLE_MAIL.length,
          messages: SAMPLE_MAIL,
        }),
      ],
    };
  }

  if ((q.includes("whatsapp") || q.includes("texts")) && !q.includes("send")) {
    return {
      steps: [
        makeStep("whatsapp.read_digest", "observe", "Message check uses Observe-tier digest read; never sends.", "completed", {
          demo: true,
          conversations: SAMPLE_WHATSAPP,
        }),
      ],
    };
  }

  if (q.includes("find") && (q.includes("contact") || q.includes("disha") || q.includes("aarav") || q.includes("mom"))) {
    const target = q.includes("aarav") ? SAMPLE_CONTACTS[2] : q.includes("mom") ? SAMPLE_CONTACTS[1] : SAMPLE_CONTACTS[0];
    return {
      steps: [
        makeStep("contacts.search", "observe", "Looked up matching contact locally.", "completed", {
          demo: true,
          matches: [target],
        }),
      ],
    };
  }

  if (q.includes("remind")) {
    const reminderText = request.replace(/^remind me( to)?\s*/i, "").trim() || request;
    return {
      steps: [
        makeStep(
          "system.set_reminder",
          "prepare",
          "Reminders are Prepare-tier: staged locally without sending anything externally.",
          "completed",
          { demo: true, staged_reminder: reminderText, status: "staged_locally" },
        ),
      ],
    };
  }

  if (q.includes("reserve") || q.includes("table") || q.includes("book")) {
    const searchStep = makeStep(
      "reservations.search_slots",
      "observe",
      "Checked venue availability first before proposing any booking.",
      "completed",
      { demo: true, venue: "Luna", party_size: 4, available_slots: ["19:30", "20:15", "21:00"] },
    );
    if (q.includes("book")) {
      const bookStep = makeStep(
        "reservations.create",
        "execute",
        "Creating a reservation commits externally (Execute tier) and stops for explicit approval.",
        "waiting_approval",
      );
      return {
        steps: [searchStep, bookStep],
        pendingApproval: {
          step: bookStep,
          diff_card: { venue: "Luna", party_size: 4, at: "20:15 tonight", guest_name: "Udbhav" },
        },
      };
    }
    return { steps: [searchStep] };
  }

  if (q.includes("send") || q.includes("message") || q.includes("reply") || q.includes("text ")) {
    const recipient = q.includes("mom") || q.includes("mother") ? "Mom" : q.includes("aarav") ? "Aarav" : "Disha";
    const contact = SAMPLE_CONTACTS.find((c) => c.name === recipient) ?? SAMPLE_CONTACTS[0];
    const match = request.match(/saying\s+(.+)$/i) ?? request.match(/to\s+\w+\s+(.+)$/i);
    const content = match?.[1]?.trim() || "Running 10 minutes late — see you soon.";

    const lookup = makeStep("contacts.search", "observe", `Resolved '${recipient}' in local contacts first.`, "completed", {
      demo: true,
      matches: [contact],
    });
    const sendStep = makeStep(
      "system.send_message",
      "execute",
      "Outbound messages are Execute-tier in the frozen registry and require an exact diff card approval.",
      "waiting_approval",
      null,
      [{ tool: "whatsapp.read_digest", reason: "Rejected: user requested sending a new message.", rejected: true }],
    );
    return {
      steps: [lookup, sendStep],
      pendingApproval: {
        step: sendStep,
        diff_card: {
          recipient: contact.name,
          recipient_identity: contact.phone,
          channel: "whatsapp (demo)",
          content,
        },
      },
    };
  }

  if (q.includes("light") || q.includes("lamp") || q.includes("thermostat") || q.includes("ac ") || q.includes("smart home")) {
    const check = makeStep("smart_home.device_status", "observe", "Read current smart-home device state first.", "completed", {
      demo: true,
      device: "Desk Lamp",
      state: "off",
    });
    const control = makeStep(
      "smart_home.control",
      "execute",
      "Changing physical device state is Execute-tier and requires explicit approval.",
      "waiting_approval",
    );
    return {
      steps: [check, control],
      pendingApproval: {
        step: control,
        diff_card: { device_name: "Desk Lamp", action: "set_power", value: q.includes("off") ? "off" : "on" },
      },
    };
  }

  if (q.includes("pay") || q.includes("transfer") || q.includes("delete") || q.includes("publish")) {
    const step = makeStep(
      "system.register_payment",
      "critical",
      "Financial, deletion, and irreversible actions are statically classified as Critical (approval + PIN + 5s cooldown).",
      "waiting_approval",
    );
    return {
      steps: [step],
      pendingApproval: {
        step,
        diff_card: {
          action: "Simulated Critical Gate",
          payee: "Demo Sandbox Ledger",
          amount: "0.00 (simulation)",
          currency: "USD",
          note: "Use demo PIN 1234 after the 5-second cooldown to test staged cancel/undo.",
        },
      },
    };
  }

  // Fallback for unknown freeform text in static browser demo: refuse unknown tool honestly instead of inventing one.
  return {
    steps: [
      makeStep(
        "notes.read_recent",
        "observe",
        "No local Ollama planner is attached in the static browser demo; checked recent local notes instead of guessing an unverified tool.",
        "completed",
        {
          demo: true,
          note: "Freeform requests outside built-in workflows require the local Ollama planner (`python run_vioris.py`).",
          recent_notes: ["Architecture review checklist", "Demo workflows: Brief me, Send a message, Reserve a table, Pay (Critical PIN 1234)"],
        },
      ),
    ],
  };
}

function buildRemoteFrameDataUrl(lastEvents: string[]): string {
  const time = new Date().toLocaleTimeString();
  const lines = lastEvents.slice(-4);
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="960" height="540" viewBox="0 0 960 540">
    <defs>
      <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
        <stop offset="0%" stop-color="#0b0c14"/>
        <stop offset="100%" stop-color="#171426"/>
      </linearGradient>
    </defs>
    <rect width="960" height="540" fill="url(#bg)"/>
    <rect x="32" y="28" width="896" height="484" rx="14" fill="#12131f" stroke="#2c2d45"/>
    <circle cx="58" cy="52" r="6" fill="#ef4444"/><circle cx="78" cy="52" r="6" fill="#f59e0b"/><circle cx="98" cy="52" r="6" fill="#10b981"/>
    <text x="128" y="57" fill="#9ca3af" font-family="monospace" font-size="13">VIORIS REMOTE SANDBOX · SIMULATED FRAME · ${time}</text>
    <rect x="56" y="84" width="848" height="398" rx="10" fill="#090a10" stroke="#23243a"/>
    <text x="84" y="132" fill="#c4b5fd" font-family="sans-serif" font-size="22" font-weight="600">Simulated Laptop Screen (Browser Demo)</text>
    <text x="84" y="164" fill="#9ca3af" font-family="sans-serif" font-size="14">Real screen capture runs locally through computer_agent on port 8430 over Tailscale.</text>
    <text x="84" y="218" fill="#67e8f9" font-family="monospace" font-size="14">Recent simulated remote inputs:</text>
    ${
      lines.length === 0
        ? `<text x="84" y="250" fill="#6b7280" font-family="monospace" font-size="13">(none yet — try typing or clicking in the Input panel)</text>`
        : lines
            .map(
              (line, i) =>
                `<text x="84" y="${250 + i * 28}" fill="#e5e7eb" font-family="monospace" font-size="13">&gt; ${line.replace(/[<>&"]/g, "")}</text>`,
            )
            .join("")
    }
  </svg>`;
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

export function resetDemoState(): void {
  state = createInitialState();
}

export const demoApi = {
  health: async (): Promise<GatewayHealth> => ({
    status: "ok",
    service: "browser-demo",
    registry_frozen: true,
    tools_registered: 51,
    paired_devices: state.devices.filter((d) => !d.revoked).length,
    pairing_enabled: true,
  }),

  tasks: async (): Promise<Task[]> => state.tasks.map((t) => ({ ...t, steps: [...t.steps] })),

  task: async (id: string): Promise<Task> => {
    const found = state.tasks.find((item) => item.task_id === id);
    if (!found) throw new Error("Task not found");
    return { ...found, steps: [...found.steps] };
  },

  createTask: async (text: string) => {
    const trimmed = text.trim();
    const lower = trimmed.toLowerCase();
    if (KILL_PHRASES.some((phrase) => lower.includes(phrase))) {
      const stopped: string[] = [];
      for (const task of state.tasks) {
        if (!["completed", "failed", "cancelled", "stopped"].includes(task.status)) {
          task.status = "stopped";
          task.updated_at = nowIso();
          for (const step of task.steps) {
            if (!["completed", "failed", "cancelled", "stopped"].includes(step.status)) {
              step.status = "stopped";
            }
          }
          stopped.push(task.task_id);
        }
      }
      state.approvals = [];
      state.remoteSession = null;
      appendEvent(state, {
        actor: "kill_switch",
        action: "stopped",
        detail: { phrase: trimmed, stopped_count: stopped.length },
      });
      return { task: null, task_id: null, killed: true, stopped };
    }

    const taskId = nextId(state, "task");
    appendEvent(state, {
      task_id: taskId,
      actor: "gateway",
      action: "command_received",
      detail: { request: trimmed },
    });

    const planned = planDemoRequest(trimmed);
    for (const step of planned.steps) {
      appendEvent(state, {
        task_id: taskId,
        actor: "planner",
        action: "planned_step",
        detail: { tool: step.tool, step: step.step_id, risk: step.risk_level },
      });
      if (step.status === "completed") {
        appendEvent(state, {
          task_id: taskId,
          actor: "task_runner",
          action: "executed",
          detail: { tool: step.tool, step: step.step_id },
        });
        appendEvent(state, {
          task_id: taskId,
          actor: "verifier",
          action: "verified",
          detail: { tool: step.tool, step: step.step_id, demo: true },
        });
      }
    }

    let status: Task["status"] = "completed";
    if (planned.pendingApproval) {
      status = "waiting_approval";
      const approvalId = nextId(state, "apr");
      state.approvals.unshift({
        approval_id: approvalId,
        task_id: taskId,
        step_id: planned.pendingApproval.step.step_id,
        tool: planned.pendingApproval.step.tool,
        risk_level: planned.pendingApproval.step.risk_level,
        status: "pending",
        diff_card: planned.pendingApproval.diff_card,
        created_at: nowIso(),
      });
      appendEvent(state, {
        task_id: taskId,
        actor: "permission_engine",
        action: "requested_approval",
        detail: {
          tool: planned.pendingApproval.step.tool,
          step: planned.pendingApproval.step.step_id,
          approval: approvalId,
          risk: planned.pendingApproval.step.risk_level,
        },
      });
    } else {
      appendEvent(state, {
        task_id: taskId,
        actor: "task_runner",
        action: "command_completed",
        detail: { status: "completed" },
      });
    }

    const task: Task = {
      task_id: taskId,
      request: trimmed,
      status,
      risk_level: highestRisk(planned.steps),
      steps: planned.steps,
      created_at: nowIso(),
      updated_at: nowIso(),
    };
    state.tasks.unshift(task);
    return { task, task_id: taskId, blocked_tools: planned.blockedTools ?? [] };
  },

  runTask: async (id: string) => ({ task: await demoApi.task(id) }),

  pauseTask: async (id: string) => {
    const task = state.tasks.find((item) => item.task_id === id);
    if (!task) throw new Error("Task not found");
    task.status = "paused";
    task.updated_at = nowIso();
    appendEvent(state, { task_id: id, actor: "user", action: "state_transition", detail: { status: "paused" } });
    return { task };
  },

  resumeTask: async (id: string) => {
    const task = state.tasks.find((item) => item.task_id === id);
    if (!task) throw new Error("Task not found");
    task.status = state.approvals.some((a) => a.task_id === id) ? "waiting_approval" : "running";
    task.updated_at = nowIso();
    appendEvent(state, { task_id: id, actor: "user", action: "state_transition", detail: { status: task.status } });
    return { task };
  },

  cancelTask: async (id: string) => {
    const task = state.tasks.find((item) => item.task_id === id);
    if (!task) throw new Error("Task not found");
    task.status = "cancelled";
    task.updated_at = nowIso();
    for (const step of task.steps) {
      if (!["completed", "failed"].includes(step.status)) step.status = "cancelled";
    }
    state.approvals = state.approvals.filter((a) => a.task_id !== id);
    appendEvent(state, { task_id: id, actor: "user", action: "cancelled", detail: { status: "cancelled" } });
    return { task };
  },

  retryStep: async (taskId: string, stepId: string) => {
    const task = state.tasks.find((item) => item.task_id === taskId);
    const step = task?.steps.find((item) => item.step_id === stepId);
    if (!task || !step) throw new Error("Step not found");
    step.status = "failed";
    step.error = "Demo connector still cannot send externally — run `python run_vioris.py` locally with live credentials to deliver.";
    task.updated_at = nowIso();
    appendEvent(state, {
      task_id: taskId,
      actor: "task_runner",
      action: "failed",
      detail: { tool: step.tool, step: step.step_id, reason: "demo_transport_refused" },
    });
    return { task };
  },

  explainTask: async (id: string): Promise<TaskExplanation> => {
    const task = state.tasks.find((item) => item.task_id === id);
    if (!task) {
      return { task_id: id, request: "", status: "completed", explanation: "Task not found.", steps: [], found: false };
    }
    return {
      task_id: task.task_id,
      request: task.request,
      status: task.status,
      found: true,
      explanation: `Planned ${task.steps.length} step${task.steps.length === 1 ? "" : "s"} for "${task.request}" using the frozen 51-tool permission registry.`,
      steps: task.steps.map((step) => ({
        step_id: step.step_id,
        tool: step.tool,
        chosen_reason: step.reasoning ?? `Selected ${step.tool} to satisfy the request.`,
        alternatives: step.alternatives ?? [],
        risk_rationale: `Static tier '${step.risk_level}' assigned by the frozen registry.`,
        user_request: task.request,
        created_at: step.created_at,
        source: "recorded",
      })),
    };
  },

  explainStep: async (taskId: string, stepId: string) => {
    const exp = await demoApi.explainTask(taskId);
    const step = exp.steps.find((s) => s.step_id === stepId) ?? exp.steps[0];
    if (!step) throw new Error("Step not found");
    return { ...step, explanation: step.chosen_reason };
  },

  askWhy: async (query: string): Promise<WhyAnswer> => {
    const q = query.toLowerCase();
    for (const task of state.tasks) {
      for (const step of task.steps) {
        if (
          q.includes(step.tool.split(".")[0]) ||
          q.includes("mail") && step.tool.includes("gmail") ||
          q.includes("disha") && task.request.toLowerCase().includes("disha") ||
          q.includes("calendar") && step.tool.includes("calendar") ||
          q.includes("whatsapp") && step.tool.includes("whatsapp") ||
          q.includes("message") && step.tool.includes("send_message")
        ) {
          return {
            query,
            found: true,
            query_type: "recorded_reasoning",
            explanation: `In "${task.request}", Vioris chose ${step.tool} (${step.risk_level} tier): ${step.reasoning ?? "Recorded in task ledger."}`,
          };
        }
      }
    }
    const latest = state.tasks[0];
    if (latest && latest.steps[0]) {
      const s = latest.steps[0];
      return {
        query,
        found: true,
        query_type: "latest_task_fallback",
        explanation: `Most recent task ("${latest.request}") used ${s.tool} (${s.risk_level}): ${s.reasoning ?? "Matched deterministic workflow."}`,
      };
    }
    return {
      query,
      found: false,
      query_type: "no_match",
      explanation: "No matching step record found in the current browser demo session.",
    };
  },

  recentReasoning: async () => {
    const exp = await Promise.all(state.tasks.slice(0, 4).map((t) => demoApi.explainTask(t.task_id)));
    return exp.flatMap((e) => e.steps);
  },

  approvals: async (): Promise<Approval[]> => [...state.approvals],

  approve: async (id: string, pin?: string) => {
    const idx = state.approvals.findIndex((item) => item.approval_id === id);
    if (idx === -1) throw new Error("Approval not found or already resolved");
    const approval = state.approvals[idx];
    const task = state.tasks.find((item) => item.task_id === approval.task_id);
    const step = task?.steps.find((item) => item.step_id === approval.step_id);

    if (approval.risk_level === "critical") {
      if (pin !== DEMO_PIN) {
        throw new Error(`Invalid demo PIN. Use ${DEMO_PIN} to test the Critical second-factor gate.`);
      }
      const created = new Date(approval.created_at.endsWith("Z") ? approval.created_at : `${approval.created_at}Z`).getTime();
      if (Date.now() - created < 5000) {
        throw new Error("Critical cooldown active — wait 5 seconds before confirming.");
      }
    }

    state.approvals.splice(idx, 1);
    appendEvent(state, {
      task_id: approval.task_id,
      actor: "user",
      action: "approved",
      detail: { approval: approval.approval_id, tool: approval.tool, step: approval.step_id },
    });

    if (approval.risk_level === "critical" && task && step) {
      const stageId = nextId(state, "stg");
      state.stages.unshift({
        stage_id: stageId,
        tool: approval.tool,
        task_id: task.task_id,
        step_id: step.step_id,
        description: "Staged Critical action with cancel & undo window",
        status: "staged",
        diff_card: approval.diff_card,
        created_at: nowIso(),
        execute_after_seconds: 15,
        undo_window_seconds: 20,
        undoable: true,
      });
      step.status = "running";
      task.status = "running";
      task.updated_at = nowIso();
      return { approved: true, staged: stageId, task };
    }

    if (approval.tool === "computer.start_remote_session" && task && step) {
      const sessionId = nextId(state, "rem");
      const timeout = Number(approval.diff_card.timeout_minutes ?? 5);
      state.remoteSession = {
        session_id: sessionId,
        device_id: "dev_demo_browser",
        expires_at: nowIso(timeout * 60_000),
      };
      step.status = "completed";
      step.result = { demo: true, session_id: sessionId, status: "remote_session_opened_in_demo" };
      task.status = "completed";
      task.updated_at = nowIso();
      appendEvent(state, {
        task_id: task.task_id,
        actor: "computer_agent",
        action: "verified",
        detail: { tool: approval.tool, session_id: sessionId },
      });
      return { approved: true, task };
    }

    // Honest demo mode: external writes (messaging, reservations, smart home) refuse delivery after approval.
    if (task && step) {
      step.status = "failed";
      step.error =
        "Demo transport refused external write: browser demo never claims to send messages, book venues, or control hardware. Run `python run_vioris.py` locally with live connectors.";
      task.status = "failed";
      task.updated_at = nowIso();
      appendEvent(state, {
        task_id: task.task_id,
        actor: "task_runner",
        action: "executed",
        detail: { tool: approval.tool, step: step.step_id },
      });
      appendEvent(state, {
        task_id: task.task_id,
        actor: "connectors",
        action: "failed",
        detail: { tool: approval.tool, step: step.step_id, reason: "demo_transport_refused" },
      });
    }
    return { approved: true, task };
  },

  reject: async (id: string) => {
    const idx = state.approvals.findIndex((item) => item.approval_id === id);
    if (idx === -1) throw new Error("Approval not found or already resolved");
    const approval = state.approvals.splice(idx, 1)[0];
    const task = state.tasks.find((item) => item.task_id === approval.task_id);
    const step = task?.steps.find((item) => item.step_id === approval.step_id);
    if (task && step) {
      step.status = "cancelled";
      task.status = "cancelled";
      task.updated_at = nowIso();
    }
    appendEvent(state, {
      task_id: approval.task_id,
      actor: "user",
      action: "rejected",
      detail: { approval: approval.approval_id, tool: approval.tool, step: approval.step_id },
    });
    return { rejected: true, task };
  },

  stages: async (): Promise<Stage[]> => {
    syncStages();
    return [...state.stages];
  },

  cancelStage: async (id: string) => {
    const stage = state.stages.find((s) => s.stage_id === id);
    if (!stage) throw new Error("Stage not found");
    stage.status = "cancelled";
    const task = state.tasks.find((t) => t.task_id === stage.task_id);
    const step = task?.steps.find((s) => s.step_id === stage.step_id);
    if (task && step) {
      step.status = "cancelled";
      task.status = "cancelled";
      task.updated_at = nowIso();
    }
    appendEvent(state, {
      task_id: stage.task_id,
      actor: "user",
      action: "cancelled",
      detail: { stage: id, tool: stage.tool },
    });
    return { cancelled: true };
  },

  undoStage: async (id: string) => {
    const stage = state.stages.find((s) => s.stage_id === id);
    if (!stage) throw new Error("Stage not found");
    stage.status = "undone";
    stage.undoable = false;
    const task = state.tasks.find((t) => t.task_id === stage.task_id);
    const step = task?.steps.find((s) => s.step_id === stage.step_id);
    if (task && step) {
      step.status = "cancelled";
      step.result = { demo: true, undone: true };
      task.status = "cancelled";
      task.updated_at = nowIso();
    }
    appendEvent(state, {
      task_id: stage.task_id,
      actor: "user",
      action: "state_transition",
      detail: { stage: id, tool: stage.tool, status: "undone" },
    });
    return { undone: true };
  },

  stopEverything: async () => {
    const stoppedCount = state.tasks.filter(
      (t) => !["completed", "failed", "cancelled", "stopped"].includes(t.status),
    ).length;
    for (const task of state.tasks) {
      if (!["completed", "failed", "cancelled", "stopped"].includes(task.status)) {
        task.status = "stopped";
        task.updated_at = nowIso();
        for (const step of task.steps) {
          if (!["completed", "failed", "cancelled", "stopped"].includes(step.status)) {
            step.status = "stopped";
          }
        }
      }
    }
    state.approvals = [];
    state.remoteSession = null;
    appendEvent(state, {
      actor: "user",
      action: "stopped",
      detail: { stopped: stoppedCount },
    });
    return { result: { stopped: stoppedCount } };
  },

  activity: async () => ({ events: [...state.events], chain_ok: true }),

  memory: async (): Promise<MemoryItem[]> => [...state.memories],

  remember: async (body: {
    category: string;
    content: string;
    source: string;
    user_opted_in: boolean;
    confidence?: number;
  }) => {
    if (body.category === "sensitive" && !body.user_opted_in) {
      throw new Error("Sensitive memories require explicit opt-in.");
    }
    const item: MemoryItem = {
      memory_id: nextId(state, "mem"),
      category: body.category as MemoryItem["category"],
      content: body.content,
      source: body.source,
      confidence: body.confidence ?? 1,
      user_opted_in: body.user_opted_in,
      created_at: nowIso(),
      updated_at: nowIso(),
    };
    state.memories.unshift(item);
    return { memory: item };
  },

  correctMemory: async (id: string, body: { content: string; category?: string }) => {
    const item = state.memories.find((m) => m.memory_id === id);
    if (!item) throw new Error("Memory not found");
    item.content = body.content;
    if (body.category) item.category = body.category as MemoryItem["category"];
    item.updated_at = nowIso();
    return { memory: item };
  },

  forget: async (id: string) => {
    state.memories = state.memories.filter((m) => m.memory_id !== id);
    return { deleted: true };
  },

  connections: async (): Promise<ConnectionsResponse> => {
    const connections: ConnectionsResponse["connections"] = [
      { id: "gmail", name: "Gmail", category: "communication", configured: true, mode: "demo", detail: "2 sample unread threads", capabilities: ["read_unread", "react", "send_reply"], note: "Sample reads only in browser demo. Real OAuth runs locally via --gmail." },
      { id: "calendar", name: "Google Calendar", category: "communication", configured: true, mode: "demo", detail: "2 upcoming sample events", capabilities: ["read_upcoming"], note: "Read-only by construction; sample schedule in browser demo." },
      { id: "whatsapp", name: "WhatsApp Web", category: "communication", configured: true, mode: "demo", detail: "2 sample conversations", capabilities: ["read_digest", "send_message"], note: "Reads return sample data. Outbound writes refuse honestly." },
      { id: "contacts", name: "Contacts", category: "communication", configured: true, mode: "demo", detail: "3 sample contacts", capabilities: ["search", "relationship_match"], note: "Includes relationship aliases (e.g. 'my wife', 'Disha')." },
      { id: "notes", name: "Local Notes", category: "knowledge", configured: true, mode: "demo", detail: "Sample markdown notes", capabilities: ["read_recent"], note: "Simulated read-only notes store." },
      { id: "bookmarks", name: "Bookmarks", category: "knowledge", configured: true, mode: "demo", detail: "Sample links", capabilities: ["search"], note: "Simulated bookmark search." },
      { id: "history", name: "Browser History", category: "knowledge", configured: true, mode: "demo", detail: "Sample history", capabilities: ["read_recent"], note: "Simulated recent browsing metadata." },
      { id: "cloud_files", name: "Cloud Files", category: "knowledge", configured: true, mode: "demo", detail: "Sample documents", capabilities: ["read_recent"], note: "Simulated recent file index." },
      { id: "telephony", name: "Telephony", category: "actions", configured: false, mode: "off", detail: "In-app call only in v1", capabilities: ["prepare_call"], note: "Vioris never auto-dials external phone networks." },
      { id: "reservations", name: "Reservations", category: "actions", configured: true, mode: "demo", detail: "Sample venue availability", capabilities: ["search_slots", "create"], note: "Availability is sample data; bookings refuse delivery in demo." },
      { id: "smart_home", name: "Smart Home", category: "actions", configured: true, mode: "demo", detail: "Sample device state", capabilities: ["device_status", "control"], note: "Device toggles require approval and refuse in demo." },
      { id: "computer", name: "Computer Agent", category: "local", configured: true, mode: "local", detail: "Simulated sandbox frame", capabilities: ["start_remote_session", "capture_screenshot", "describe_screen"], note: "Browser demo generates simulated frames; real control runs locally on port 8430." },
      { id: "memory", name: "Memory Service", category: "local", configured: true, mode: "local", detail: "In-browser memory ledger", capabilities: ["episodic", "semantic", "opt_in_sensitive"], note: "Backed by browser state in demo mode; SQLite/Postgres locally." },
      { id: "ollama", name: "Local LLM (Ollama)", category: "local", configured: false, mode: "off", detail: "Deterministic planner active", capabilities: ["freeform_planning"], note: "Known workflows run deterministically without a model; freeform planning uses local Ollama." },
    ];
    const configured_count = connections.filter((c) => c.configured).length;
    return { demo_mode: true, connections, configured_count, total: connections.length };
  },

  systemStatus: async (): Promise<SystemStatus> => ({
    registry_frozen: true,
    tools_registered: 51,
    demo_mode: true,
    critical_actions: "unlocked",
    critical_note: `Browser demo sandbox: Critical PIN is ${DEMO_PIN} with 5s cooldown enforced. Nothing real executes.`,
    local_only: true,
    task_runner: "browser-demo",
    memory_service: "browser-demo",
    computer_agent: "browser-demo",
    task_runner_state: { reachable: true, detail: "Simulated in browser memory" },
    memory_state: { reachable: true, detail: "Simulated in browser memory" },
    computer_agent_state: { reachable: true, detail: "Simulated preview frames" },
  }),

  devices: async (): Promise<Device[]> => [...state.devices],

  revokeDevice: async (id: string) => {
    const dev = state.devices.find((d) => d.device_id === id);
    if (!dev) throw new Error("Device not found");
    dev.revoked = true;
    return { revoked: true };
  },

  connectedDevices: async () => ({ phones: 1, laptops: 1, total: 2 }),

  remoteSession: async (): Promise<RemoteSession | null> => {
    if (!state.remoteSession) return null;
    const exp = state.remoteSession.expires_at ? new Date(state.remoteSession.expires_at).getTime() : Infinity;
    if (Date.now() > exp) {
      state.remoteSession = null;
      return null;
    }
    return { ...state.remoteSession };
  },

  startRemote: async (name: string, timeoutMinutes: number) => {
    const taskId = nextId(state, "task");
    const step = makeStep(
      "computer.start_remote_session",
      "execute",
      "Remote screen/input sessions require explicit Execute-tier approval with device & duration.",
      "waiting_approval",
    );
    const approvalId = nextId(state, "apr");
    state.tasks.unshift({
      task_id: taskId,
      request: `Start ${timeoutMinutes}-minute remote session for ${name}`,
      status: "waiting_approval",
      risk_level: "execute",
      steps: [step],
      created_at: nowIso(),
      updated_at: nowIso(),
    });
    state.approvals.unshift({
      approval_id: approvalId,
      task_id: taskId,
      step_id: step.step_id,
      tool: "computer.start_remote_session",
      risk_level: "execute",
      status: "pending",
      diff_card: { device_name: name, timeout_minutes: timeoutMinutes },
      created_at: nowIso(),
    });
    appendEvent(state, {
      task_id: taskId,
      actor: "permission_engine",
      action: "requested_approval",
      detail: { tool: "computer.start_remote_session", step: step.step_id, approval: approvalId },
    });
    return { task: taskId, note: "Approval queued for simulated remote session." };
  },

  endRemote: async () => {
    state.remoteSession = null;
    state.remoteLog = [];
    appendEvent(state, { actor: "user", action: "state_transition", detail: { remote: "ended" } });
    return { ended: true };
  },

  lockRemote: async () => {
    state.remoteSession = null;
    state.remoteLog = [];
    appendEvent(state, { actor: "user", action: "state_transition", detail: { remote: "locked_and_ended" } });
    return { locked: true };
  },

  remoteInput: async (body: { session_id: string; action: string; text?: string; x?: number; y?: number }) => {
    if (!state.remoteSession || state.remoteSession.session_id !== body.session_id) {
      throw new Error("No active remote session");
    }
    const entry =
      body.action === "type"
        ? `type "${body.text ?? ""}"`
        : `${body.action} (${body.x ?? 0}, ${body.y ?? 0})`;
    state.remoteLog.push(entry);
    return { ok: true, simulated: true };
  },

  screenshot: async (): Promise<string> => {
    if (!state.remoteSession) throw new Error("No active remote session");
    return buildRemoteFrameDataUrl(state.remoteLog);
  },

  calls: async (): Promise<CallSession[]> =>
    state.calls.map(({ items: _items, spoken: _spoken, ended: _ended, ...rest }) => ({ ...rest })),

  triggerCall: async () => {
    const callId = nextId(state, "call");
    const call: DemoCallState = {
      call_id: callId,
      status: "ringing",
      source: "browser-demo",
      turns: 0,
      created_at: nowIso(),
      spoken: false,
      ended: false,
      items: [
        { kind: "mail", id: "msg_101", from: "Prof. Nair", title: "Capstone review slot moved to 16:30", detail: "Please bring the architecture slide and audit log export." },
        { kind: "whatsapp", from: "Disha", title: "WhatsApp from Disha", detail: "Hey, are we still on for coffee at 5?" },
        { kind: "calendar", title: "Data Science Lab Sync at 14:00", detail: "Room 304" },
      ],
    };
    state.calls.unshift(call);
    return { call_id: callId, status: call.status, note: "Simulated proactive call created in browser demo." };
  },

  callTriggers: async (): Promise<CallTrigger[]> => [...state.triggers],

  createCallTrigger: async (input: CreateCallTriggerInput) => {
    const trigger: CallTrigger = {
      trigger_id: nextId(state, "trg"),
      kind: input.kind,
      label: input.label ?? "",
      at: input.at ?? "",
      match: input.match ?? "",
      enabled: true,
      one_shot: Boolean(input.one_shot),
      created_at: nowIso(),
      last_fired_at: null,
      fired_task_ids: [],
    };
    state.triggers.unshift(trigger);
    return { trigger };
  },

  deleteCallTrigger: async (id: string) => {
    state.triggers = state.triggers.filter((t) => t.trigger_id !== id);
    return { trigger_id: id, deleted: true };
  },

  speakCall: async (id: string) => {
    const call = state.calls.find((c) => c.call_id === id);
    if (!call) throw new Error("Call not found");
    call.spoken = true;
    call.status = "active";
    call.turns += 1;
    return {
      status: "active",
      spoken_text:
        "Good evening — two demo items need attention: Prof. Nair moved your Capstone review to 16:30, and Disha asked on WhatsApp if coffee at 5 is still on. Would you like details or to queue a reply?",
    };
  },

  callMessage: async (id: string, text: string) => {
    const call = state.calls.find((c) => c.call_id === id);
    if (!call) throw new Error("Call not found");
    call.turns += 1;
    const q = text.toLowerCase();

    if (q.includes("bye") || q.includes("that's all") || q.includes("thats all") || q.includes("hang up")) {
      call.status = "completed";
      call.ended = true;
      return {
        response_text: "Closing this call session now. Any queued approvals remain in your Approvals tab.",
        digest_status: "completed",
      };
    }

    if (q.includes("mail") || q.includes("text") || q.includes("go on") || q.includes("detail")) {
      return {
        response_text:
          "Mail (sample): Prof. Nair moved the Capstone review to 16:30 in Seminar Hall B, and GitHub reports CI checks passed. WhatsApp (sample): Disha asked 'Hey, are we still on for coffee at 5?'. Say 'reply to Disha saying yes' to stage an Execute approval.",
        digest_status: "active",
      };
    }

    if (q.includes("reply") || q.includes("message") || q.includes("tell ")) {
      const created = await demoApi.createTask(
        q.includes("disha") ? text : "Send a message to Disha saying Yes, 5pm works!",
      );
      return {
        response_text:
          "Prepared a message to Disha. Because sending is Execute-tier, it is waiting for your approval in the Approvals tab — never sent from voice alone.",
        action: { type: "not_sent", recipient: "Disha", status: "waiting_approval", task_id: created.task_id },
        digest_status: "active",
      };
    }

    return {
      response_text:
        "Got it. In this demo call you can ask for mail or WhatsApp details, say 'reply to Disha saying yes', or say 'that's all, bye' to close the call.",
      digest_status: "active",
    };
  },

  callStatus: async (id: string) => {
    const call = state.calls.find((c) => c.call_id === id);
    if (!call) throw new Error("Call not found");
    return {
      status: call.status,
      turns: call.turns,
      items_count: call.items.length,
      pending_actions: state.approvals.length,
    };
  },
};
