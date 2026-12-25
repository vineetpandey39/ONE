import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { CSSProperties, PointerEvent as ReactPointerEvent } from 'react';
import {
  BarChart3,
  BookOpen,
  BrainCircuit,
  CalendarClock,
  ChevronUp,
  Code2,
  Contact,
  Cpu,
  Database,
  DollarSign,
  ExternalLink,
  HardDrive,
  Mail,
  Megaphone,
  Palette,
  PenTool,
  RefreshCw,
  Search,
  Send,
  Rocket,
  Settings2,
  Share2,
  ShieldCheck,
  Sparkles,
  Square,
  Target,
  Users,
  UploadCloud,
  Volume2,
  VolumeX,
  Wallet,
  X,
  type LucideIcon,
} from 'lucide-react';
import { getBase } from '../lib/api';
import { PostForgeBoard } from '../components/PostForgeBoard';
import { JarvisCore } from './JarvisCore';
import type { CoreState } from './JarvisCore';
import './one-cockpit.css';

type Agent = { id: string; name: string; role: string };

// Maps an agent's name/role to a representative icon, mirroring the labeled
// hub-and-spoke look (Strategist, Researcher, Sales, Ops, Design, CRM, ...)
// from the reference dashboard. Falls back to the agent's first initial
// when nothing matches, so unfamiliar/custom agent names never break.
const AGENT_ICON_RULES: Array<[RegExp, LucideIcon]> = [
  [/strateg/i, Target],
  [/research/i, Search],
  [/chief|staff|manager|coord/i, Users],
  [/sales|lead|revenue/i, DollarSign],
  [/finance|invoice|payment|billing/i, Wallet],
  [/ops|operation/i, Settings2],
  [/dev|engineer|build|code/i, Code2],
  [/analy|data|metric/i, BarChart3],
  [/social|content|market/i, Share2],
  [/crm|contact|client/i, Contact],
  [/design|brand|creative/i, Palette],
  [/calendar|schedule/i, RefreshCw],
  [/drive|file|storage|doc/i, HardDrive],
  [/mail|inbox|email/i, Mail],
  [/memory|recall|note/i, BrainCircuit],
  [/engineering|system|infra/i, Cpu],
];

function agentIcon(agent: Agent): LucideIcon | null {
  const haystack = `${agent.name} ${agent.role}`;
  for (const [pattern, Icon] of AGENT_ICON_RULES) {
    if (pattern.test(haystack)) return Icon;
  }
  return null;
}
type Job = { id: string; agent_id: string; task: string; mode: string; status: string; progress: number; result?: string; error?: string; created_at?: string; updated_at?: string };
type Memory = { title: string; path: string; updated: string; preview: string };
type MemoryGraphNode = {
  id: string;
  title: string;
  path: string;
  kind: 'folder' | 'note' | 'conversation';
  updated: string;
  preview: string;
  weight: number;
};
type MemoryGraphEdge = { source: string; target: string; kind: string };
type MemoryGraph = {
  nodes: MemoryGraphNode[];
  edges: MemoryGraphEdge[];
  connected: boolean;
  vault_notes: number;
};
type JobhuntApplication = {
  opportunity_id: string;
  date_found: string;
  source: string;
  company: string;
  role: string;
  location: string;
  job_url: string;
  posted_date: string;
  fit_score: string;
  status: string;
  resume_version: string;
  email_status: string;
  applied_status: string;
  next_action: string;
  last_touched: string;
  notes: string;
  brief_path: string;
  resume_notes_path: string;
};
type JobhuntBoard = {
  summary: {
    tracked: number;
    visible: number;
    draft_ready: number;
    email_drafts_ready: number;
    not_applied: number;
    tracker_csv: string;
    inbox: string;
    latest_scan?: Record<string, unknown>;
  };
  status_counts: Record<string, number>;
  email_counts: Record<string, number>;
  applied_counts: Record<string, number>;
  applications: JobhuntApplication[];
};
type ModelRoute = { scope: string; model: string; engine: string };
type ModelStatus = {
  engine: string;
  router_model: string;
  agent: string;
  nemotron_model: string;
  nemotron_ready: boolean;
  nvidia: { host: string; api_key_configured: boolean };
  route_map: ModelRoute[];
};
type OneStatus = {
  online: boolean;
  model: string;
  model_status?: ModelStatus;
  agents: Agent[];
  jobs: Job[];
  // The newest real job per agent, straight from the queue. `jobs` above is a
  // system-wide window of 12 and drops an agent as soon as anything busier
  // runs, so anything tracking a mission across a floor reads this instead.
  latest_by_agent?: Record<string, Job>;
  obsidian: { connected: boolean; path: string; notes: number };
  memories: Memory[];
};
// `live` marks a voice-turn line that's still in progress (see the
// voice-bridge status poll below) -- it gets updated in place as more
// speech streams in, rather than appended as a new line each time.
type Line = { role: 'one' | 'user'; text: string; live?: boolean };
type AudioDevice = { deviceId: string; label: string };
type WakeEvent = { id: number; created_at: string; transcript: string; recognized: number; summary: string };
type CredentialVaultEntry = {
  section: string;
  key: string;
  configured: boolean;
  active: boolean;
  deletable: boolean;
  masked: string;
};
type CredentialVault = {
  path: string;
  exists: boolean;
  count: number;
  entries: CredentialVaultEntry[];
};
type ConnectionPreset = {
  id: string;
  label: string;
  section: string;
  keys: string[];
  note: string;
};
type CompanyTrigger = {
  id: string;
  name: string;
  agent_id: string;
  mode: string;
  cron_expression: string | null;
  timezone: string;
  enabled: number;
  next_fire_epoch: number;
  last_fire_epoch: number | null;
  last_job_id: string | null;
};

const PUBLISHING_FLOW: Array<{
  id: string;
  name: string;
  label: string;
  icon: LucideIcon;
}> = [
  { id: 'hermes', name: 'HERMES', label: 'Portfolio head', icon: BookOpen },
  { id: 'biblos', name: 'BIBLOS', label: 'Demand proof', icon: Search },
  { id: 'scribe', name: 'SCRIBE', label: 'Manuscript factory', icon: PenTool },
  { id: 'mercury', name: 'MERCURY', label: 'Rights & route', icon: Share2 },
  { id: 'imprimatur', name: 'IMPRIMATUR', label: 'KDP & ASIN', icon: UploadCloud },
  { id: 'olympus', name: 'OLYMPUS', label: 'Publish approval', icon: ShieldCheck },
  { id: 'peitho', name: 'PEITHO', label: 'Launch creative', icon: Megaphone },
  { id: 'leda', name: 'LEDA', label: 'Consented audience', icon: Users },
  { id: 'metron', name: 'METRON', label: 'Attribution', icon: BarChart3 },
];
type TriggerFire = {
  id: number;
  trigger_id: string;
  fired_at: string;
  outcome: string;
  job_id: string | null;
  detail: string;
};

const coreUrl = (path: string) => `${getBase()}${path}`;
const coreFetch = (path: string, init?: RequestInit) => fetch(coreUrl(path), init);

function normalizeSpeechText(text: string) {
  return text.toLowerCase().replace(/[^a-z0-9\s]/g, ' ').replace(/\s+/g, ' ').trim();
}

// Agent names are stored and displayed in ALL CAPS (AGENTS dict in
// one_agents/runtime.py) for branding, but browser speechSynthesis engines
// treat unrecognized ALL-CAPS tokens as initialisms and spell them out
// letter by letter (confirmed live: "JOBHUNT" -> "J-O-B-H-U-N-T",
// "HEPHAISTOS" -> letter by letter). Title Case (and splitting JOBHUNT into
// its two real words) routes them through the engine's normal
// grapheme-to-phoneme path instead, so they're spoken as names.
const AGENT_NAME_PRONUNCIATION: Record<string, string> = {
  TITAN: 'Titan',
  ALFA: 'Alfa',
  JOBHUNT: 'Job Hunt',
  BETA: 'Beta',
  HERMES: 'Hermes',
  ARES: 'Ares',
  APOLLO: 'Apollo',
  ATHENA: 'Athena',
  HEPHAISTOS: 'Hephaistos',
  POSEIDON: 'Poseidon',
  ZEUS: 'Zeus',
};
const AGENT_NAME_PATTERN = new RegExp(
  `\\b(${Object.keys(AGENT_NAME_PRONUNCIATION).join('|')})\\b`,
  'g',
);

function isClearOneCommand(text: string) {
  const normalized = normalizeSpeechText(text);
  if (!normalized) return false;
  if (/\b(wake up one|hey one|hi one|hello one|one|jarvis)\b/.test(normalized)) return true;
  if (/\b(run|activate|start|open|search|scan|find|show|summarize|tell|stop|pause)\b/.test(normalized)
    && /\b(titan|alfa|alpha|athena|obsidian|memory|agent|lead|postforge)\b/.test(normalized)) return true;
  return false;
}

const DEFAULT_STATUS: OneStatus = {
  online: false,
  // Confirmed live (2026-07-19): the actual multi-engine router only knows
  // the models one.env's ONE_ROUTER_MODEL registers (llama3.1:8b) --
  // config.toml's [intelligence] default_model ("qwen3.5:2b") isn't a real
  // registered model and was never the live path. Sending it as a fallback
  // model name threw a hard 500 ("Model 'qwen3.5:2b' not found in any
  // engine") whenever a chat request fired before /v1/status had loaded.
  model: 'llama3.1:8b',
  model_status: undefined,
  agents: [],
  jobs: [],
  obsidian: { connected: false, path: '', notes: 0 },
  memories: [],
};

const DEFAULT_CREDENTIAL_VAULT: CredentialVault = {
  path: '',
  exists: false,
  count: 0,
  entries: [],
};

const CONNECTION_PRESETS: ConnectionPreset[] = [
  { id: 'gmail', label: 'Gmail', section: 'gmail', keys: ['GMAIL_ADDRESS', 'GMAIL_APP_PASSWORD', 'GMAIL_CLIENT_ID', 'GMAIL_CLIENT_SECRET', 'GMAIL_REFRESH_TOKEN'], note: 'Jobhunt drafts, outbound mail, inbox workflows' },
  { id: 'whatsapp', label: 'WhatsApp', section: 'whatsapp', keys: ['WHATSAPP_ACCESS_TOKEN', 'WHATSAPP_PHONE_NUMBER_ID'], note: 'Message and lead workflows' },
  { id: 'instagram', label: 'Instagram', section: 'instagram_post', keys: ['INSTAGRAM_ACCESS_TOKEN', 'INSTAGRAM_BUSINESS_ACCOUNT_ID'], note: 'IA/PostForge publishing' },
  { id: 'facebook', label: 'Facebook', section: 'facebook_post', keys: ['FACEBOOK_PAGE_ACCESS_TOKEN', 'FACEBOOK_PAGE_ID'], note: 'Page publishing' },
  { id: 'openai', label: 'OpenAI', section: 'image_generate', keys: ['OPENAI_API_KEY'], note: 'Image generation fallback' },
  { id: 'fal', label: 'fal.ai', section: 'video_generate', keys: ['FAL_KEY'], note: 'Video/lip-sync pipeline' },
  { id: 'nvidia', label: 'NVIDIA', section: 'custom', keys: ['NVIDIA_API_KEY', 'NEMOTRON_MODEL'], note: 'Nemotron reasoning route' },
  { id: 'huggingface', label: 'Hugging Face', section: 'custom', keys: ['HF_TOKEN', 'HUGGINGFACE_HUB_TOKEN'], note: 'Local FLUX gated models' },
  { id: 'elevenlabs', label: 'ElevenLabs', section: 'custom', keys: ['ELEVENLABS_API_KEY'], note: 'Voice generation' },
  { id: 'leonardo', label: 'Leonardo', section: 'leonardo_video_generate', keys: ['LEONARDO_API_KEY'], note: 'IA image/video provider' },
];

export function OneCockpit() {
  const [status, setStatus] = useState<OneStatus>(DEFAULT_STATUS);
  // Two-click confirm for the dashboard "kill job" button, tracked in state
  // rather than window.confirm() -- a native dialog blocks the page's JS
  // thread while open, which is fine for a person clicking with a real
  // mouse but made this untestable via CDP automation (confirmed live
  // 2026-08-16: Input.dispatchMouseEvent and even a synthesized Return
  // keypress both timed out against an open confirm() dialog). Clicking
  // Kill once arms it; a second click within 6s actually cancels; anything
  // else (another click elsewhere, or the timeout) disarms it.
  const [pendingKillJobId, setPendingKillJobId] = useState<string | null>(null);
  // In-flight guard for the "Mark Uploaded" button (SCRIBE, awaiting_upload
  // jobs only) -- see confirmUpload below for why this doesn't need the
  // two-click pattern pendingKillJobId uses.
  const [confirmingUploadJobId, setConfirmingUploadJobId] = useState<string | null>(null);
  // The listing evidence ONE now requires before a book counts as uploaded.
  // Held here rather than per-card so both "Mark Uploaded" buttons share one
  // dialog instead of duplicating a form in two places.
  const [uploadJobId, setUploadJobId] = useState<string | null>(null);
  const [uploadForm, setUploadForm] = useState({ marketplace: '', asin: '', listing_url: '' });
  const [uploadError, setUploadError] = useState('');
  const [command, setCommand] = useState('');
  const [lines, setLines] = useState<Line[]>([
    { role: 'one', text: 'ONE command core ready. Speak or type a command.' },
  ]);
  const [busy, setBusy] = useState(false);
  const [recording, setRecording] = useState(false);
  const [nativeRecording, setNativeRecording] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [voiceEnabled, setVoiceEnabled] = useState(true);
  const [memoryOpen, setMemoryOpen] = useState(false);
  const [vaultPath, setVaultPath] = useState('');
  const [memoryMessage, setMemoryMessage] = useState('');
  const [memoryFlash, setMemoryFlash] = useState(false);
  const [memoryGraph, setMemoryGraph] = useState<MemoryGraph>({ nodes: [], edges: [], connected: false, vault_notes: 0 });
  const [selectedMemory, setSelectedMemory] = useState<MemoryGraphNode | null>(null);
  const [audioDevices, setAudioDevices] = useState<AudioDevice[]>([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState(() => window.localStorage.getItem('one-microphone') || '');
  const [micLevel, setMicLevel] = useState(0);
  const [micError, setMicError] = useState('');
  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const audioContextRef = useRef<AudioContext | null>(null);
  const meterFrameRef = useRef<number | null>(null);
  const lastWakeEventRef = useRef<number | null>(null);
  // Tracks whether the CURRENT in-progress voice turn's user line has
  // already been appended to `lines` -- lets the assistant-side live text
  // (below) know whether to update the existing placeholder line in place
  // or start a fresh one. Resets whenever live_user_text goes empty
  // (between turns).
  const voiceTurnUserAppendedRef = useRef(false);
  const oneVoiceRef = useRef<SpeechSynthesisVoice | null>(null);
  const voiceLockedRef = useRef(false);
  const speechQueueRef = useRef<string[]>([]);
  const speechActiveRef = useRef(false);
  const spokenEchoRef = useRef<string[]>([]);
  const lastSpeechEndedAtRef = useRef(0);
  const [speaking, setSpeaking] = useState(false);
  // Drawer stays hidden on the orb screen, but opens directly into the
  // tracking dashboard when the user taps Agents & Results.
  const [drawerOpen, setDrawerOpen] = useState(false);
  const linesRef = useRef<Line[]>([]);
  // JARVIS Voice Mode: a live Deepgram Voice Agent session (Flux STT + a
  // redacted cloud brain + Aura-2 TTS over one socket, all audio handled
  // server-side via sounddevice -- see voice_bridge/client.py). Billed per
  // connected minute, so it's an explicit on/off toggle polled at the same
  // cadence as the rest of /v1/one/status, never implied. As of 2026-08-11
  // this is the only live voice input path -- ring-click STT is disabled
  // and Always Listening is fully removed (both backed up in
  // _backup_2026-08-11_voice_layer_cleanup/).
  const [voiceBridgeActive, setVoiceBridgeActive] = useState(false);
  const [voiceBridgeState, setVoiceBridgeState] = useState<'idle' | 'listening' | 'thinking' | 'speaking'>('idle');
  const [voiceBridgeError, setVoiceBridgeError] = useState<string | null>(null);
  useEffect(() => { linesRef.current = lines; }, [lines]);
  // Holographic orb interaction: a 3D tilt that follows the cursor/finger,
  // and a trail of sparkle particles spawned wherever the orb is touched,
  // so it reads as a live hologram rather than a flat glowing circle.
  const orbRef = useRef<HTMLDivElement | null>(null);
  const [orbTilt, setOrbTilt] = useState({ x: 0, y: 0 });
  const [sparkles, setSparkles] = useState<Array<{ id: number; x: number; y: number; hue: number }>>([]);
  const sparkleSeq = useRef(0);
  const lastSparkleAt = useRef(0);

  const spawnSparkle = useCallback((clientX: number, clientY: number) => {
    const node = orbRef.current;
    if (!node) return;
    const rect = node.getBoundingClientRect();
    const x = ((clientX - rect.left) / rect.width) * 100;
    const y = ((clientY - rect.top) / rect.height) * 100;
    const id = sparkleSeq.current++;
    const hue = Math.random() > 0.45 ? 195 : 42;
    setSparkles((current) => [...current.slice(-22), { id, x, y, hue }]);
    window.setTimeout(() => setSparkles((current) => current.filter((sparkle) => sparkle.id !== id)), 760);
  }, []);

  const handleOrbPointerMove = useCallback((event: ReactPointerEvent<HTMLDivElement>) => {
    const node = orbRef.current;
    if (!node) return;
    const rect = node.getBoundingClientRect();
    const px = (event.clientX - rect.left) / rect.width - 0.5;
    const py = (event.clientY - rect.top) / rect.height - 0.5;
    setOrbTilt({ x: py * -22, y: px * 22 });
    const now = performance.now();
    if (now - lastSparkleAt.current > 55) {
      lastSparkleAt.current = now;
      spawnSparkle(event.clientX, event.clientY);
    }
  }, [spawnSparkle]);

  const handleOrbPointerLeave = useCallback(() => {
    setOrbTilt({ x: 0, y: 0 });
  }, []);

  const handleOrbPointerDown = useCallback((event: ReactPointerEvent<HTMLDivElement>) => {
    for (let i = 0; i < 8; i += 1) {
      const angle = (Math.PI * 2 * i) / 8;
      spawnSparkle(event.clientX + Math.cos(angle) * 14, event.clientY + Math.sin(angle) * 14);
    }
  }, [spawnSparkle]);

  const [jobhuntBoard, setJobhuntBoard] = useState<JobhuntBoard>({
    summary: { tracked: 0, visible: 0, draft_ready: 0, email_drafts_ready: 0, not_applied: 0, tracker_csv: '', inbox: '' },
    status_counts: {},
    email_counts: {},
    applied_counts: {},
    applications: [],
  });
  const [companyTriggers, setCompanyTriggers] = useState<CompanyTrigger[]>([]);
  const [triggerFires, setTriggerFires] = useState<TriggerFire[]>([]);
  const [triggerAction, setTriggerAction] = useState<string | null>(null);
  const [triggerMessage, setTriggerMessage] = useState('');
  // issueTitles kept alongside the count so the HUD can point a status dot at
  // the specific agent a self-diagnosis issue names (e.g. "IA is failing
  // often") instead of only showing an aggregate issue count.
  const [health, setHealth] = useState<{ status: string; issues: number; issueTitles: string[] }>({ status: 'unknown', issues: 0, issueTitles: [] });
  const [cdpSessions, setCdpSessions] = useState<{ bad: number; total: number; known: boolean }>({ bad: 0, total: 0, known: false });
  // Glass chat window is only visible while ONE is actively speaking/replying,
  // then fades out after a short quiet window — so it isn't parked on screen.
  const [glassVisible, setGlassVisible] = useState(false);
  const [credentialVault, setCredentialVault] = useState<CredentialVault>(DEFAULT_CREDENTIAL_VAULT);
  const [credentialVaultMessage, setCredentialVaultMessage] = useState('');
  const [credentialActionKey, setCredentialActionKey] = useState<string | null>(null);
  const [selectedConnectionId, setSelectedConnectionId] = useState(CONNECTION_PRESETS[0].id);
  const selectedConnection = CONNECTION_PRESETS.find((preset) => preset.id === selectedConnectionId) || CONNECTION_PRESETS[0];
  const [credentialForm, setCredentialForm] = useState({ section: selectedConnection.section, key: selectedConnection.keys[0], value: '' });
  // The orb stage is fixed full-viewport and the results drawer is its own
  // fixed, internally-scrolling overlay, so the page itself never needs to
  // scroll. No overflow override needed here anymore.

  const refreshJobhuntBoard = useCallback(async () => {
    try {
      const response = await coreFetch('/v1/jobhunt/board?limit=50', { cache: 'no-store' });
      if (!response.ok) throw new Error('offline');
      const data = await response.json();
      setJobhuntBoard(data);
    } catch {
      setJobhuntBoard((current) => current);
    }
  }, []);

  useEffect(() => {
    void refreshJobhuntBoard();
    const timer = window.setInterval(refreshJobhuntBoard, 8000);
    return () => window.clearInterval(timer);
  }, [refreshJobhuntBoard]);

  const refreshCompanyTriggers = useCallback(async () => {
    try {
      const response = await coreFetch('/v1/one/triggers', { cache: 'no-store' });
      if (!response.ok) throw new Error('Trigger service unavailable');
      const data = await response.json();
      setCompanyTriggers(data.triggers || []);
      setTriggerFires(data.recent_fires || []);
    } catch {
      setTriggerMessage('ONE trigger service is offline.');
    }
  }, []);

  useEffect(() => {
    void refreshCompanyTriggers();
    const timer = window.setInterval(refreshCompanyTriggers, 10000);
    return () => window.clearInterval(timer);
  }, [refreshCompanyTriggers]);

  async function updateCompanyTrigger(trigger: CompanyTrigger, action: 'enable' | 'disable' | 'fire') {
    setTriggerAction(`${trigger.id}:${action}`);
    setTriggerMessage('');
    try {
      const response = await coreFetch(`/v1/one/triggers/${encodeURIComponent(trigger.id)}/${action}`, { method: 'POST' });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || `Could not ${action} trigger`);
      setTriggerMessage(action === 'fire' ? `${trigger.name} queued for the ONE scheduler.` : `${trigger.name} ${action}d.`);
      await refreshCompanyTriggers();
    } catch (error) {
      setTriggerMessage(error instanceof Error ? error.message : 'Trigger action failed.');
    } finally {
      setTriggerAction(null);
    }
  }

  const refreshCredentialVault = useCallback(async () => {
    try {
      const response = await coreFetch('/v1/one/credential-vault', { cache: 'no-store' });
      if (!response.ok) throw new Error('offline');
      const data = await response.json();
      setCredentialVault({
        path: data.path || '',
        exists: Boolean(data.exists),
        count: Number(data.count || 0),
        entries: data.entries || [],
      });
    } catch {
      setCredentialVault((current) => ({ ...current, exists: false }));
    }
  }, []);

  useEffect(() => {
    void refreshCredentialVault();
    const timer = window.setInterval(refreshCredentialVault, 10000);
    return () => window.clearInterval(timer);
  }, [refreshCredentialVault]);

  async function deleteVaultCredential(entry: CredentialVaultEntry) {
    setCredentialActionKey(entry.key);
    setCredentialVaultMessage('');
    try {
      const response = await coreFetch(`/v1/one/credential-vault/${encodeURIComponent(entry.section)}/${encodeURIComponent(entry.key)}`, { method: 'DELETE' });
      if (!response.ok) throw new Error('Delete failed');
      setCredentialVaultMessage(`${entry.key} removed from vault and cleared from the current ONE process.`);
      await refreshCredentialVault();
    } catch (error) {
      setCredentialVaultMessage(error instanceof Error ? error.message : 'Delete failed.');
    } finally {
      setCredentialActionKey(null);
    }
  }

  async function saveVaultCredential() {
    const section = credentialForm.section.trim() || selectedConnection.section || 'custom';
    const key = credentialForm.key.trim().toUpperCase();
    const value = credentialForm.value.trim();
    if (!key || !value) {
      setCredentialVaultMessage('Credential key and value are required.');
      return;
    }
    setCredentialActionKey(key);
    setCredentialVaultMessage('');
    try {
      const response = await coreFetch('/v1/one/credential-vault', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ section, key, value }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.detail || 'Save failed');
      setCredentialForm((current) => ({ ...current, key, value: '' }));
      setCredentialVaultMessage(`${key} saved under ${section} and loaded in the current ONE process.`);
      await refreshCredentialVault();
    } catch (error) {
      setCredentialVaultMessage(error instanceof Error ? error.message : 'Save failed.');
    } finally {
      setCredentialActionKey(null);
    }
  }

  function editVaultCredential(entry: CredentialVaultEntry) {
    setSelectedConnectionId(CONNECTION_PRESETS.find((preset) => preset.section === entry.section && preset.keys.includes(entry.key))?.id || selectedConnectionId);
    setCredentialForm({ section: entry.section, key: entry.key, value: '' });
    setCredentialVaultMessage(`Enter a new value for ${entry.key}. Existing secret stays hidden.`);
  }

  function pickConnection(preset: ConnectionPreset) {
    setSelectedConnectionId(preset.id);
    setCredentialForm({ section: preset.section, key: preset.keys[0], value: '' });
    setCredentialVaultMessage('');
  }
  const refreshStatus = useCallback(async () => {
    try {
      const response = await coreFetch('/v1/one/status', { cache: 'no-store' });
      if (!response.ok) throw new Error('offline');
      const data = await response.json();
      setStatus(data);
      if (data.obsidian?.path) setVaultPath(data.obsidian.path);
    } catch {
      setStatus((current) => ({ ...current, online: false }));
    }
  }, []);

  // Dashboard "kill job" action. A queued/running job can get stuck forever
  // if the process polling it goes stale -- confirmed live 2026-08-16: a
  // system sleep/wake cycle killed a SCRIBE job's polling loop without ever
  // raising the exception that would have marked it failed normally, so it
  // sat showing RUNNING for hours after the underlying LAO pipeline had
  // actually finished. Previously the only fix was asking Claude Code to
  // manually poke the sqlite row.
  const cancelJob = useCallback(async (jobId: string) => {
    setPendingKillJobId(null);
    try {
      const response = await coreFetch(`/v1/one/jobs/${jobId}/cancel`, { method: 'POST' });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        console.error('Could not cancel job:', body.detail || response.statusText);
        return;
      }
    } catch (err) {
      console.error('Could not reach ONE to cancel the job:', err);
      return;
    }
    refreshStatus();
  }, [refreshStatus]);

  // Click 1 arms the kill (shows "Confirm?"); click 2 within 6s fires it.
  const handleKillClick = useCallback((jobId: string) => {
    if (pendingKillJobId === jobId) {
      cancelJob(jobId);
      return;
    }
    setPendingKillJobId(jobId);
    window.setTimeout(() => {
      setPendingKillJobId((current) => (current === jobId ? null : current));
    }, 6000);
  }, [pendingKillJobId, cancelJob]);

  // Single click, unlike Kill -- this confirms real-world progress (the
  // Chairman already uploaded the book), it doesn't destroy anything, so
  // there's no accidental-click blast radius worth a two-click guard.
  // The backend holds it a few seconds for the SCRIBE/PEITHO celebration
  // choreography, so this tracks in-flight to disable the button meanwhile
  // rather than letting a second click race the first.
  const openUploadDialog = useCallback((jobId: string) => {
    setUploadError('');
    setUploadForm({ marketplace: '', asin: '', listing_url: '' });
    setUploadJobId(jobId);
  }, []);

  // This used to fire a bare POST with no body, which is exactly how a book
  // got recorded as published with upload_evidence: null. ONE refuses that
  // now, so the evidence is collected first and the server's reason is shown
  // rather than logged to a console nobody has open.
  const confirmUpload = useCallback(async () => {
    const jobId = uploadJobId;
    if (!jobId) return;
    setConfirmingUploadJobId(jobId);
    setUploadError('');
    try {
      const response = await coreFetch(`/v1/one/jobs/${jobId}/confirm-upload`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          upload_evidence: {
            marketplace: uploadForm.marketplace.trim(),
            asin: uploadForm.asin.trim(),
            listing_url: uploadForm.listing_url.trim(),
          },
        }),
      });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        setUploadError(String(body.detail || response.statusText));
        return;
      }
    } catch (err) {
      setUploadError('Could not reach ONE to confirm the upload.');
      return;
    } finally {
      setConfirmingUploadJobId(null);
    }
    setUploadJobId(null);
    refreshStatus();
  }, [uploadJobId, uploadForm, refreshStatus]);

  const refreshMemoryGraph = useCallback(async () => {
    try {
      const response = await coreFetch('/v1/one/memory-graph?limit=95', { cache: 'no-store' });
      if (!response.ok) throw new Error('offline');
      const data = await response.json();
      setMemoryGraph({
        nodes: data.nodes || [],
        edges: data.edges || [],
        connected: Boolean(data.connected),
        vault_notes: Number(data.vault_notes || 0),
      });
    } catch {
      setMemoryGraph((current) => ({ ...current, connected: false }));
    }
  }, []);

  useEffect(() => {
    refreshStatus();
    const timer = window.setInterval(refreshStatus, 3000);
    return () => window.clearInterval(timer);
  }, [refreshStatus]);

  // JARVIS Voice Mode: while a session is active, poll its real turn-state
  // (driven by Deepgram's own UserStartedSpeaking/AgentThinking/
  // AgentStartedSpeaking events on the backend) so the ring reflects actual
  // Deepgram state, not a guess. Stops polling the moment the toggle is off.
  useEffect(() => {
    if (!voiceBridgeActive) return;
    let cancelled = false;
    const poll = async () => {
      try {
        const r = await coreFetch('/v1/voice-bridge/status', { cache: 'no-store' });
        if (!r.ok || cancelled) return;
        const data = await r.json();
        if (cancelled) return;
        setVoiceBridgeState(data.state || 'idle');
        setVoiceBridgeError(data.error || null);

        // Surface the LIVE conversation in the glass chat window -- it was
        // wired to typed chat and the old wake-word flow, never to JARVIS
        // Voice Mode. Confirmed live (2026-08-12) that showing text only
        // once a turn fully completed made the window permanently display
        // the PREVIOUS turn while ONE was actually speaking the current one
        // ("delay hai... ek message piche chal rahi hai"). live_user_text/
        // live_assistant_text update on every Deepgram ConversationText
        // chunk, so this now tracks speech as it actually happens.
        const liveUser = (data.live_user_text as string) || '';
        const liveAssistant = (data.live_assistant_text as string) || '';

        if (!liveUser) {
          // Between turns -- next turn's user line should append fresh,
          // not be mistaken for a continuation of the last one.
          voiceTurnUserAppendedRef.current = false;
        } else if (!voiceTurnUserAppendedRef.current) {
          voiceTurnUserAppendedRef.current = true;
          setLines((current) => [...current.slice(-6), { role: 'user', text: liveUser }]);
        }

        if (liveAssistant) {
          setLines((current) => {
            const last = current[current.length - 1];
            if (last && last.role === 'one' && last.live) {
              // Same turn, more speech streamed in -- update in place
              // rather than appending a new line per chunk.
              return [...current.slice(0, -1), { role: 'one', text: liveAssistant, live: true }];
            }
            return [...current.slice(-7), { role: 'one', text: liveAssistant, live: true }];
          });
        }

        if (!data.active) setVoiceBridgeActive(false);
      } catch {
        // transient -- next poll will retry
      }
    };
    poll();
    const timer = window.setInterval(poll, 700);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [voiceBridgeActive]);

  async function toggleVoiceBridge() {
    if (voiceBridgeActive) {
      setVoiceBridgeActive(false);
      try {
        await coreFetch('/v1/voice-bridge/stop', { method: 'POST' });
      } catch {
        // best-effort -- status poll would have caught it anyway
      }
      return;
    }
    setVoiceBridgeError(null);
    voiceTurnUserAppendedRef.current = false; // a new session starts with no turn in progress
    try {
      const r = await coreFetch('/v1/voice-bridge/start', { method: 'POST' });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) {
        setVoiceBridgeError(data.detail || 'Voice bridge failed to start.');
        return;
      }
      setVoiceBridgeActive(true);
      setVoiceBridgeState('listening');
    } catch {
      setVoiceBridgeError('Voice bridge failed to start.');
    }
  }

  // Reliability: poll ONE's self-diagnosis so the HEALTH tile reflects the
  // supervisor + canaries at a glance (green = healthy, else issue count).
  useEffect(() => {
    const load = async () => {
      try {
        const r = await coreFetch('/v1/one/self-diagnosis', { cache: 'no-store' });
        if (!r.ok) return;
        const d = await r.json();
        const titles: string[] = Array.isArray(d.issues) ? d.issues.map((i: { title?: string }) => i.title || '') : [];
        setHealth({ status: d.status || 'unknown', issues: d.issue_count || 0, issueTitles: titles });
      } catch {
        // best-effort; the tile just shows unknown if this is unreachable.
      }
    };
    void load();
    const t = window.setInterval(load, 20000);
    return () => window.clearInterval(t);
  }, []);

  // CDP session logins: red SESSIONS tile when any persistent browser session is logged out.
  useEffect(() => {
    const load = async () => {
      try {
        const r = await coreFetch('/v1/one/cdp-sessions', { cache: 'no-store' });
        if (!r.ok) return;
        const d = await r.json();
        const c = d.counts || {};
        setCdpSessions({ bad: (c.logged_out || 0) + (c.error || 0), total: Array.isArray(d.sessions) ? d.sessions.length : 0, known: !!d.updated_at });
      } catch {
        // best-effort
      }
    };
    void load();
    const t = window.setInterval(load, 60000);
    return () => window.clearInterval(t);
  }, []);

  // The glass window tracks ONE's real response lifecycle: it appears the
  // instant ONE starts working on a reply and stays up for the WHOLE time ONE
  // is either generating (busy) or speaking it aloud (`speaking` = TTS is
  // audibly playing, true until the whole utterance queue drains) -- and,
  // since JARVIS Voice Mode was wired in, also while Deepgram itself is
  // thinking/speaking (voiceBridgeState), which this window never reflected
  // before. It only vanishes once ONE has genuinely finished -- a 5s grace
  // after everything goes quiet (restored to the original spec) absorbs the
  // gap between "generated" and the first spoken word, and any gap between
  // chunks, so it never flickers off mid-response.
  useEffect(() => {
    if (busy || speaking || voiceBridgeState === 'thinking' || voiceBridgeState === 'speaking') {
      setGlassVisible(true);
      return; // hold open through the entire think + speak cycle
    }
    const hide = window.setTimeout(() => setGlassVisible(false), 5000);
    return () => window.clearTimeout(hide);
  }, [busy, speaking, voiceBridgeState]);

  useEffect(() => {
    void refreshMemoryGraph();
    const timer = window.setInterval(refreshMemoryGraph, 12000);
    return () => window.clearInterval(timer);
  }, [refreshMemoryGraph]);

  useEffect(() => () => {
    streamRef.current?.getTracks().forEach((track) => track.stop());
    if (meterFrameRef.current) window.cancelAnimationFrame(meterFrameRef.current);
    void audioContextRef.current?.close();
    window.speechSynthesis?.cancel();
  }, []);

  const refreshAudioDevices = useCallback(async () => {
    const browserDevices = navigator.mediaDevices?.enumerateDevices
      ? (await navigator.mediaDevices.enumerateDevices())
        .filter((device) => device.kind === 'audioinput')
        .map((device, index) => ({ deviceId: device.deviceId, label: `Browser: ${device.label || `Microphone ${index + 1}`}` }))
      : [];
    let nativeDevices: AudioDevice[] = [];
    let nativeDefault = '';
    try {
      const response = await coreFetch('/v1/speech/devices', { cache: 'no-store' });
      const payload = await response.json();
      nativeDevices = (payload.devices || []).map((device: { index: number; name: string; host_api?: string }) => ({
        deviceId: `native:${device.index}`,
        label: `Windows: ${device.name}${device.host_api ? ` (${device.host_api.replace('Windows ', '')})` : ''}`,
      }));
      nativeDefault = `native:${payload.default_device}`;
    } catch {
      // Browser capture remains available when native capture is unavailable.
    }
    // Keep browser capture as the default path. Native capture is useful as a
    // fallback, but on some Windows audio stacks PortAudio/WASAPI can fail even
    // when Chrome can record the same microphone correctly.
    const devices = [...browserDevices, ...nativeDevices];
    setAudioDevices(devices);
    if (selectedDeviceId && !devices.some((device) => device.deviceId === selectedDeviceId)) {
      setSelectedDeviceId('');
      window.localStorage.removeItem('one-microphone');
    }
  }, [selectedDeviceId]);

  useEffect(() => {
    void refreshAudioDevices();
    navigator.mediaDevices?.addEventListener?.('devicechange', refreshAudioDevices);
    return () => navigator.mediaDevices?.removeEventListener?.('devicechange', refreshAudioDevices);
  }, [refreshAudioDevices]);

  const lockOneVoice = useCallback(() => {
    if (!('speechSynthesis' in window) || voiceLockedRef.current) return;
    const voices = window.speechSynthesis.getVoices();
    if (!voices.length) return;
    const savedVoice = window.localStorage.getItem('one-voice-uri');
    const preferred = voices.find((voice) => voice.voiceURI === savedVoice)
      || voices.find((voice) => /microsoft ryan.*natural/i.test(voice.name))
      || voices.find((voice) => /microsoft (david|mark|guy)/i.test(voice.name))
      || voices.find((voice) => /google uk english male|daniel/i.test(voice.name))
      || voices.find((voice) => /^en[-_](in|gb|us)/i.test(voice.lang))
      || voices[0];
    oneVoiceRef.current = preferred;
    voiceLockedRef.current = true;
    window.localStorage.setItem('one-voice-uri', preferred.voiceURI);
  }, []);

  const playNextSpeech = useCallback(function playNextSpeech() {
    if (!voiceEnabled || !('speechSynthesis' in window) || speechActiveRef.current) return;
    lockOneVoice();
    if (!voiceLockedRef.current) return;
    const next = speechQueueRef.current.shift();
    if (!next) { setSpeaking(false); return; }
    const utterance = new SpeechSynthesisUtterance(next);
    utterance.voice = oneVoiceRef.current;
    utterance.lang = oneVoiceRef.current?.lang || 'en-IN';
    utterance.rate = 0.96;
    utterance.pitch = 0.72;
    utterance.volume = 1;
    speechActiveRef.current = true;
    // Heartbeat on the core orb is driven by real speech playback, not by a
    // generic "busy" flag -- it turns on the instant audio actually starts
    // and off the instant the queue genuinely empties, so the pulse always
    // matches when ONE is audibly talking.
    utterance.onstart = () => setSpeaking(true);
    const finish = () => {
      speechActiveRef.current = false;
      if (!speechQueueRef.current.length) {
        lastSpeechEndedAtRef.current = Date.now();
        setSpeaking(false);
      }
      window.setTimeout(playNextSpeech, 35);
    };
    utterance.onend = finish;
    utterance.onerror = finish;
    window.speechSynthesis.speak(utterance);
  }, [lockOneVoice, voiceEnabled]);

  useEffect(() => {
    if (!voiceEnabled) setSpeaking(false);
  }, [voiceEnabled]);

  useEffect(() => {
    if (!('speechSynthesis' in window)) return undefined;
    const onVoicesChanged = () => {
      lockOneVoice();
      playNextSpeech();
    };
    onVoicesChanged();
    window.speechSynthesis.addEventListener('voiceschanged', onVoicesChanged);
    const timer = window.setTimeout(onVoicesChanged, 500);
    return () => {
      window.clearTimeout(timer);
      window.speechSynthesis.removeEventListener('voiceschanged', onVoicesChanged);
    };
  }, [lockOneVoice, playNextSpeech]);

  function speak(text: string, interrupt = true) {
    if (!voiceEnabled || !('speechSynthesis' in window)) return;
    const cleanText = text
      .replace(AGENT_NAME_PATTERN, (match) => AGENT_NAME_PRONUNCIATION[match])
      .replace(/[*_#`]/g, '')
      .replace(/[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}\uFE0F]/gu, '')
      // Remove ISO timestamps (2024-07-08T23:11:45 or 2024-07-08 23:11)
      .replace(/\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2})?/g, '')
      // Remove short date formats (08-07-2024, 08/07/2024)
      .replace(/\d{2}[-/]\d{2}[-/]\d{4}/g, '')
      // Remove agent/job IDs like ALFA-001, JH-2024-08-001, etc.
      .replace(/\b[A-Z]{2,}-[\dA-Z][\w-]*/g, '')
      // Expand camelCase so TTS doesn't stutter (JobHunt \u2192 Job Hunt)
      .replace(/([a-z])([A-Z])/g, '$1 $2')
      // Hyphens between word characters \u2192 space (stops "j-o-b" being spelled out)
      .replace(/(\w)-(\w)/g, '$1 $2')
      .replace(/\s+/g, ' ')
      .trim()
      .slice(0, 900);
    if (!cleanText) return;
    spokenEchoRef.current = [
      normalizeSpeechText(cleanText),
      ...spokenEchoRef.current,
    ].filter(Boolean).slice(0, 8);
    setSpeaking(true);
    if (interrupt) {
      window.speechSynthesis.cancel();
      speechQueueRef.current = [];
      speechActiveRef.current = false;
    }
    speechQueueRef.current.push(cleanText);
    playNextSpeech();
  }

  useEffect(() => {
    let cancelled = false;
    const pollWakeEvents = async () => {
      try {
        const response = await coreFetch('/v1/one/wake-events?limit=3', { cache: 'no-store' });
        const payload = await response.json();
        const events = (payload.events || []) as WakeEvent[];
        const latest = events[0];
        if (!latest || cancelled) return;
        if (lastWakeEventRef.current === null) {
          lastWakeEventRef.current = latest.id;
          const age = Date.now() - new Date(latest.created_at).getTime();
          if (latest.recognized && age < 15000) {
            setLines((current) => [...current.slice(-7), { role: 'one', text: latest.summary }]);
            speak(latest.summary);
          }
          return;
        }
        if (latest.id > lastWakeEventRef.current) {
          lastWakeEventRef.current = latest.id;
          if (latest.recognized) {
            setLines((current) => [...current.slice(-7), { role: 'one', text: latest.summary }]);
            speak(latest.summary);
          }
        }
      } catch {
        // Wake listener may still be starting.
      }
    };
    void pollWakeEvents();
    const timer = window.setInterval(pollWakeEvents, 1500);
    return () => { cancelled = true; window.clearInterval(timer); };
  }, [voiceEnabled]);

  const sendCommand = useCallback(async (raw?: string) => {
    const text = (raw ?? command).trim();
    if (!text || busy) return;
    // Confirmed live (2026-07-19): every command was sent as a lone message
    // with zero prior turns, so ONE (and the Ghost Agent's cloud escalation
    // especially) had no way to know what it had just said -- asked
    // permission to run a command, Vineet said "Yes", and the next request
    // arrived with no memory that a question was ever asked. linesRef holds
    // the same transcript already rendered on screen; read it BEFORE this
    // turn's own placeholder lines go in below, so it's exactly the prior
    // conversation, not including the message being sent right now. Capped
    // to the last 8 lines (~4 exchanges) -- Obsidian-vault persistence
    // (already wired via _save_exchange_to_obsidian / the vault search
    // injected server-side) covers cross-session recall; this is strictly
    // about not forgetting what was just said two seconds ago.
    const history = linesRef.current
      .slice(-8)
      .filter((line) => line.text.trim())
      .map((line) => ({ role: line.role === 'one' ? 'assistant' : 'user', content: line.text }));
    setCommand('');
    setBusy(true);
    setLines((current) => [...current.slice(-6), { role: 'user', text }, { role: 'one', text: '' }]);
    const controller = new AbortController();
    // llama3.1:8b locally is currently landing real responses in 40-80s
    // (measured via traces.db, not a guess) once its tool-heavy prompt is
    // accounted for — 28s was aborting genuine in-flight responses right
    // before they arrived, not catching actually-stuck requests. 120s gives
    // headroom above the observed range; revisit downward if the backend
    // gets faster (smaller default model, trimmed tool list).
    const timeoutId = window.setTimeout(() => controller.abort(), 120_000);
    try {
      const response = await coreFetch('/v1/chat/completions', {
        signal: controller.signal,
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          model: status.model || 'llama3.1:8b',
          messages: [...history, { role: 'user', content: text }],
          stream: true,
          temperature: 0.25,
          max_tokens: 220,
        }),
      });
      if (!response.ok) {
        // Server may return plain-text or HTML on crash (not JSON) — handle both
        let errorMsg = `ONE backend error (${response.status}). Make sure Ollama is running.`;
        try {
          const payload = await response.json();
          errorMsg = payload.detail || payload.error || errorMsg;
        } catch {
          const raw = await response.text().catch(() => '');
          if (raw.trim()) errorMsg = raw.slice(0, 200).replace(/\s+/g, ' ');
        }
        throw new Error(errorMsg);
      }

      const reader = response.body?.getReader();
      if (!reader) throw new Error('ONE could not open the response stream.');
      const decoder = new TextDecoder();
      let streamBuffer = '';
      let reply = '';
      let spokenChars = 0;

      const appendToken = (token: string) => {
        if (!token) return;
        reply += token;
        setLines((current) => {
          const next = [...current];
          if (next[next.length - 1]?.role === 'one') next[next.length - 1] = { role: 'one', text: reply };
          return next;
        });
        const pending = reply.slice(spokenChars);
        const sentence = pending.match(/^([\s\S]+?[.!?])(?:\s|$)/)?.[1]?.trim();
        if (sentence && sentence.length >= 18) {
          speak(sentence, spokenChars === 0);
          spokenChars += pending.indexOf(sentence) + sentence.length;
        } else if (pending.length >= 58) {
          const splitAt = pending.lastIndexOf(' ', 58);
          if (splitAt > 30) {
            const phrase = pending.slice(0, splitAt).trim();
            speak(phrase, spokenChars === 0);
            spokenChars += splitAt;
          }
        }
      };

      while (true) {
        const { value, done } = await reader.read();
        streamBuffer += decoder.decode(value || new Uint8Array(), { stream: !done });
        const frames = streamBuffer.split('\n\n');
        streamBuffer = frames.pop() || '';
        for (const frame of frames) {
          for (const line of frame.split('\n')) {
            if (!line.startsWith('data:')) continue;
            const data = line.slice(5).trim();
            if (!data || data === '[DONE]') continue;
            try {
              const payload = JSON.parse(data);
              appendToken(String(payload.choices?.[0]?.delta?.content || ''));
            } catch {
              // Ignore malformed partial SSE frames; the next frame continues.
            }
          }
        }
        if (done) break;
      }
      if (!reply.trim()) reply = 'Command received.';
      const remainder = reply.slice(spokenChars).trim();
      if (remainder) speak(remainder, spokenChars === 0);
      setLines((current) => {
        const next = [...current];
        if (next[next.length - 1]?.role === 'one') next[next.length - 1] = { role: 'one', text: reply };
        return next;
      });
      if (status.obsidian.connected) {
        void coreFetch('/v1/one/memory', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ command: text, response: reply }),
        }).then((memoryResponse) => memoryResponse.json()).then((memory) => {
          if (memory.saved) {
            setMemoryFlash(true);
            void refreshMemoryGraph();
            window.setTimeout(() => setMemoryFlash(false), 1800);
          }
        }).catch(() => undefined);
      }
      void refreshStatus();
    } catch (error) {
      const message = error instanceof Error
        ? (error.name === 'AbortError'
            ? 'ONE took too long to respond. Try a shorter or more specific question.'
            : error.message)
        : 'ONE is offline.';
      setLines((current) => {
        const next = [...current];
        if (next[next.length - 1]?.role === 'one') next[next.length - 1] = { role: 'one', text: message };
        else next.push({ role: 'one', text: message });
        return next;
      });
    } finally {
      window.clearTimeout(timeoutId);
      setBusy(false);
    }
  }, [busy, command, refreshMemoryGraph, refreshStatus, status.model, status.obsidian.connected, voiceEnabled]);

  async function transcribe(blob: Blob) {
    setTranscribing(true);
    const controller = new AbortController();
    // GPU Whisper (large-v3-turbo/float16) transcribes a short command clip in
    // a few seconds under normal conditions. 25s gives headroom above that
    // while still failing fast instead of hanging the mic UI indefinitely --
    // this fetch previously had no timeout at all, unlike sendCommand's chat
    // call, which is why a stuck backend read as a silent, unrecoverable hang
    // rather than a clear timeout.
    const timeoutId = window.setTimeout(() => controller.abort(), 25_000);
    try {
      const form = new FormData();
      form.append('file', blob, 'one-command.webm');
      const response = await coreFetch('/v1/speech/transcribe', { method: 'POST', body: form, signal: controller.signal });
      if (!response.ok) {
        let errorMsg = 'Local speech recognition is unavailable';
        try { const p = await response.json(); errorMsg = p.detail || errorMsg; } catch { /* non-JSON error */ }
        throw new Error(errorMsg);
      }
      const payload = await response.json();
      const text = String(payload.text || '').trim();
      if (!text) throw new Error('I could not hear a clear command.');
      // Whisper's own language_probability -- low-confidence transcripts are
      // more likely to be noise/misheard words than a real command. Ask to
      // repeat instead of forwarding a guess to the LLM: previously this
      // field was returned by the backend but never read anywhere, so
      // hallucination filtering was 100% delegated to a prompt instruction
      // the model wasn't guaranteed to follow.
      const confidence = Number(payload.confidence);
      if (Number.isFinite(confidence) && confidence < 0.5) {
        setLines((current) => [...current.slice(-7), { role: 'one', text: "I didn't catch that clearly, Sir. Could you repeat it?" }]);
        return;
      }
      // No wake-word gate here: the user explicitly pressed the mic button,
      // so send whatever they said directly to ONE.
      setCommand(text);
      await sendCommand(text.replace(/^\s*(hey\s+)?one[,:]?\s*/i, ''));
    } catch (error) {
      const message = error instanceof Error
        ? (error.name === 'AbortError' ? 'Local speech recognition took too long, Sir. Please try again.' : error.message)
        : 'Transcription failed.';
      setLines((current) => [...current.slice(-7), { role: 'one', text: message }]);
    } finally {
      window.clearTimeout(timeoutId);
      setTranscribing(false);
    }
  }

  async function nativeRecord(deviceOverride?: number, opts?: { silent?: boolean }) {
    const silent = opts?.silent ?? false;
    setMicError('');
    setNativeRecording(true);
    setRecording(true);
    setMicLevel(55);
    const controller = new AbortController();
    // Same reasoning as transcribe(): this fetch previously had no timeout at
    // all. The server-side capture window itself is 4-8s, so 25s leaves
    // healthy room for capture + transcription before treating it as stuck.
    const timeoutId = window.setTimeout(() => controller.abort(), 25_000);
    try {
      const selected = selectedDeviceId.startsWith('native:') ? Number(selectedDeviceId.split(':')[1]) : undefined;
      const response = await coreFetch('/v1/speech/native-record', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        // wake_scan on the silent (always-listening) path forces the server
        // to transcribe LOCALLY -- ambient audio, including private talk, is
        // never sent to Deepgram. Only an explicit mic press (silent=false)
        // uses the cloud STT, and even then only that one command.
        body: JSON.stringify({ device: deviceOverride ?? selected, duration: silent ? 4 : 5, wake_scan: silent }),
        signal: controller.signal,
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail || 'Native microphone capture failed.');
      const text = String(payload.text || '').trim();
      if (!text) {
        // In always-listening mode, most capture windows will be ambient
        // silence between commands -- that's expected, not an error worth
        // surfacing every few seconds.
        if (silent) return;
        const peak = Number(payload.max_peak || 0);
        throw new Error(peak < 0.015
          ? 'ONE received almost silent audio. Select the WASAPI microphone and speak closer to it.'
          : 'ONE heard sound but not clear speech. Speak after the listening light turns on.');
      }
      // Whisper's own language_probability -- see transcribe() for why this
      // is checked in code now instead of only via a prompt instruction.
      const confidence = Number(payload.confidence);
      if (Number.isFinite(confidence) && confidence < 0.5) {
        // Silent (always-listening) windows treat low confidence the same as
        // ambient noise -- don't interrupt every few seconds. An explicit
        // command (button press) gets a clear "please repeat" instead of
        // being forwarded to the LLM as a guess.
        if (silent) return;
        const retryMessage = "I didn't catch that clearly, Sir. Could you repeat it?";
        setMicError(retryMessage);
        setLines((current) => [...current.slice(-7), { role: 'one', text: retryMessage }]);
        return;
      }
      const normalized = normalizeSpeechText(text);
      const soundsLikeEcho = spokenEchoRef.current.some((spoken) => (
        spoken.length > 18
        && (spoken.includes(normalized) || normalized.includes(spoken.slice(0, 90)))
      ));
      if (silent && (soundsLikeEcho || !isClearOneCommand(text))) return;
      if (!silent && soundsLikeEcho) throw new Error('ONE heard its own voice. Try again after it finishes speaking.');
      setCommand(text);
      await sendCommand(text.replace(/^\s*(hey\s+)?one[,:]?\s*/i, ''));
    } catch (error) {
      if (silent) return;
      const message = error instanceof Error
        ? (error.name === 'AbortError' ? 'Native microphone capture took too long, Sir. Please try again.' : error.message)
        : 'Native microphone capture failed.';
      setMicError(message);
      setLines((current) => [...current.slice(-7), { role: 'one', text: message }]);
    } finally {
      window.clearTimeout(timeoutId);
      setRecording(false);
      setNativeRecording(false);
      setMicLevel(0);
    }
  }

  async function startRecording() {
    setMicError('');
    if (selectedDeviceId.startsWith('native:')) {
      await nativeRecord();
      return;
    }
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new DOMException('Audio capture is unavailable in this browser.', 'NotSupportedError');
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          ...(selectedDeviceId ? { deviceId: { exact: selectedDeviceId } } : {}),
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          channelCount: 1,
        },
      });
      const track = stream.getAudioTracks()[0];
      if (!track || track.readyState !== 'live') throw new DOMException('The selected microphone is not producing a live track.', 'NotReadableError');
      streamRef.current = stream;
      chunksRef.current = [];
      await refreshAudioDevices();

      const AudioContextClass = window.AudioContext || (window as typeof window & { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (AudioContextClass) {
        const context = new AudioContextClass();
        audioContextRef.current = context;
        const analyser = context.createAnalyser();
        analyser.fftSize = 256;
        context.createMediaStreamSource(stream).connect(analyser);
        const values = new Uint8Array(analyser.frequencyBinCount);
        const updateMeter = () => {
          analyser.getByteFrequencyData(values);
          const average = values.reduce((sum, value) => sum + value, 0) / values.length;
          setMicLevel(Math.min(100, Math.round(average * 1.8)));
          meterFrameRef.current = window.requestAnimationFrame(updateMeter);
        };
        updateMeter();
      }

      const mimeType = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus']
        .find((type) => MediaRecorder.isTypeSupported(type));
      const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
      recorderRef.current = recorder;
      recorder.ondataavailable = (event) => {
        if (event.data.size) chunksRef.current.push(event.data);
      };
      recorder.onstop = () => {
        const audio = new Blob(chunksRef.current, { type: recorder.mimeType });
        stream.getTracks().forEach((track) => track.stop());
        streamRef.current = null;
        if (meterFrameRef.current) window.cancelAnimationFrame(meterFrameRef.current);
        meterFrameRef.current = null;
        setMicLevel(0);
        void audioContextRef.current?.close();
        audioContextRef.current = null;
        if (audio.size < 800) {
          setMicError('No usable audio was captured. Select another microphone and try again.');
          return;
        }
        void transcribe(audio);
      };
      recorder.onerror = () => setMicError('Chrome could not encode audio from this microphone. Select another input and retry.');
      recorder.start(250);
      setRecording(true);
    } catch (error) {
      const captureError = error as DOMException;
      if (captureError.name === 'NotAllowedError') {
        await nativeRecord();
        return;
      }
      const messages: Record<string, string> = {
        NotAllowedError: 'Chrome or Windows has denied microphone access.',
        NotFoundError: 'No microphone was found. Reconnect it and refresh devices.',
        NotReadableError: 'The microphone is busy or unavailable. Close other recording apps or select another device.',
        OverconstrainedError: 'The selected microphone is no longer available. Refresh devices and choose another input.',
        SecurityError: 'Microphone capture is blocked by browser security settings.',
        NotSupportedError: captureError.message || 'This browser cannot capture audio.',
      };
      const message = messages[captureError.name] || `${captureError.name || 'Microphone error'}: ${captureError.message || 'Unable to start recording.'}`;
      setMicError(message);
      setLines((current) => [...current.slice(-7), { role: 'one', text: message }]);
    }
  }

  function stopRecording() {
    if (recorderRef.current?.state === 'recording') recorderRef.current.stop();
    setRecording(false);
  }

  function chooseAudioDevice(deviceId: string) {
    setSelectedDeviceId(deviceId);
    if (deviceId) window.localStorage.setItem('one-microphone', deviceId);
    else window.localStorage.removeItem('one-microphone');
    setMicError('');
  }

  async function connectObsidian() {
    setMemoryMessage('Connecting...');
    try {
      const response = await coreFetch('/v1/one/obsidian', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: vaultPath }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail || 'Connection failed');
      setMemoryMessage(`${payload.notes} notes connected locally.`);
      await refreshStatus();
    } catch (error) {
      setMemoryMessage(error instanceof Error ? error.message : 'Connection failed');
    }
  }

  const activeJobs = status.jobs.filter((job) => job.status === 'queued' || job.status === 'running');
  const latestJobs = status.jobs.slice(0, 5);
  const modelStatus = status.model_status;
  function alfaResult(job: Job) {
    if (job.agent_id !== 'alfa' || !job.result) return null;
    try {
      const result = JSON.parse(job.result);
      const mrr = Number(result.mrr_pipeline_monthly ?? 0);
      const mrrPart = mrr > 0 ? ` | $${mrr.toLocaleString()}/mo MRR pipeline` : '';
      return `${result.qualified ?? 0} leads | $${Number(result.estimated_usd_low ?? 0).toLocaleString()}-$${Number(result.estimated_usd_high ?? 0).toLocaleString()}${mrrPart}`;
    } catch {
      return null;
    }
  }
  const agentExecutionSections = useMemo(() => status.agents.map((agent) => ({
    agent,
    jobs: status.jobs.filter((job) => job.agent_id === agent.id).slice(0, 3),
  })).filter((section) => section.jobs.length), [status.agents, status.jobs]);
  const publishingFlow = useMemo(() => {
    // Ask the queue for this agent's newest job, and only fall back to the
    // 12-job window when the server is older than this field. The window was
    // why the whole strip read "Awaiting mission" on the day Floor 5 published
    // a book: HERMES through IMPRIMATUR had finished hours earlier and other
    // floors had long since pushed them out of it.
    const latestFor = (agentId: string): Job | undefined =>
      status.latest_by_agent?.[agentId] ?? status.jobs.find((job) => job.agent_id === agentId);
    const resultPhase = (job?: Job) => {
      if (!job?.result) return '';
      try {
        const parsed = JSON.parse(job.result);
        return String(parsed.phase || parsed.mode || '').toLowerCase();
      } catch {
        return '';
      }
    };
    const imprimaturJob = latestFor('imprimatur');
    const imprimaturPhase = resultPhase(imprimaturJob);
    const peithoJob = latestFor('peitho');
    const launchReleased = peithoJob?.status === 'completed' || peithoJob?.status === 'successful';

    return PUBLISHING_FLOW.map((step) => {
      if (step.id === 'olympus') {
        const cleared = launchReleased || ['submitted', 'complete', 'awaiting_asin'].includes(imprimaturPhase);
        const waiting = imprimaturPhase === 'approval';
        return {
          ...step,
          state: cleared ? 'complete' : waiting ? 'gate' : 'idle',
          detail: cleared ? 'Approved and released' : waiting ? 'Decision required' : 'No title at gate',
        };
      }
      const job = latestFor(step.id);
      const upstreamReleased = launchReleased && ['hermes', 'biblos', 'scribe', 'mercury', 'imprimatur'].includes(step.id);
      const active = job?.status === 'running' || job?.status === 'queued';
      const failed = job?.status === 'failed';
      const gated = job?.status === 'awaiting_upload';
      const complete = job?.status === 'completed' || job?.status === 'successful';
      return {
        ...step,
        state: upstreamReleased ? 'complete' : failed ? 'failed' : gated ? 'gate' : active ? 'active' : complete ? 'complete' : 'idle',
        detail: upstreamReleased
          ? 'Handoff confirmed downstream'
          : job ? `${job.status.replace(/_/g, ' ')} · ${job.id.slice(0, 12)}` : 'Awaiting mission',
      };
    });
  }, [status.jobs]);
  // When a job started and where it stands: queued/started time from
  // created_at, and for a finished job the time it ended (updated_at) and how
  // long it took. Timestamps arrive as ISO strings straight from the queue db.
  function jobTiming(job: Job) {
    const toDate = (iso?: string) => {
      if (!iso) return null;
      const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`);
      return Number.isNaN(d.getTime()) ? null : d;
    };
    const started = toDate(job.created_at);
    if (!started) return null;
    const fmt = (d: Date) => d.toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false });
    const active = job.status === 'running' || job.status === 'queued';
    const ended = toDate(job.updated_at);
    if (active || !ended || ended < started) return `${job.status === 'queued' ? 'queued' : 'started'} ${fmt(started)}`;
    const sec = Math.round((ended.getTime() - started.getTime()) / 1000);
    const took = sec < 60 ? `${sec}s` : sec < 3600 ? `${Math.floor(sec / 60)}m ${sec % 60}s` : `${Math.floor(sec / 3600)}h ${Math.floor((sec % 3600) / 60)}m`;
    return `started ${fmt(started)} · ${job.status} ${fmt(ended)} · took ${took}`;
  }
  function jobResult(job: Job) {
    if (job.agent_id === 'alfa') return alfaResult(job);
    if (!job.result) return null;
    try {
      const result = JSON.parse(job.result);
      if (job.agent_id === 'jobhunt') {
        return `${result.loaded ?? 0} reviewed | ${result.new_briefs ?? 0} new briefs | ${result.duplicates ?? 0} duplicates`;
      }
      if (result.mode) return String(result.mode).replace(/-/g, ' ');
      if (result.content) return String(result.content).slice(0, 120);
      return null;
    } catch {
      return null;
    }
  }
  const memoryUniverse = useMemo(() => {
    const center = 400;
    const hash = (value: string) => Array.from(value).reduce((total, character) => ((total * 31) + character.charCodeAt(0)) >>> 0, 7);
    const groups = {
      folder: memoryGraph.nodes.filter((node) => node.kind === 'folder'),
      note: memoryGraph.nodes.filter((node) => node.kind === 'note'),
      conversation: memoryGraph.nodes.filter((node) => node.kind === 'conversation'),
    };
    const radii = { folder: 126, note: 214, conversation: 286 };
    const positions = new Map<string, MemoryGraphNode & { x: number; y: number }>();
    (Object.keys(groups) as Array<keyof typeof groups>).forEach((kind, groupIndex) => {
      const nodes = groups[kind];
      nodes.forEach((node, index) => {
        const seed = hash(node.id);
        const angle = ((Math.PI * 2 * index) / Math.max(nodes.length, 1)) - Math.PI / 2 + groupIndex * 0.19;
        const radius = radii[kind] + ((seed % 25) - 12);
        positions.set(node.id, { ...node, x: center + Math.cos(angle) * radius, y: center + Math.sin(angle) * radius });
      });
    });
    const nodes = Array.from(positions.values());
    const edges = memoryGraph.edges.flatMap((edge) => {
      const source = positions.get(edge.source);
      const target = positions.get(edge.target);
      return source && target ? [{ ...edge, sourceNode: source, targetNode: target }] : [];
    });
    return { nodes, edges };
  }, [memoryGraph]);

  // Spoke endpoints for the agent nodes, in the same 0-100 percentage space
  // as their CSS placement (--angle = 360/count * index - 90deg, radius =
  // 50% of the orbit diameter) so the SVG connector lines land exactly on
  // each node's center regardless of viewport size.
  const agentSpokes = useMemo(() => {
    const count = status.agents.length;
    if (!count) return [];
    return status.agents.map((agent, index) => {
      const angle = ((360 / count) * index - 90) * (Math.PI / 180);
      return { agent, x: 50 + 50 * Math.cos(angle), y: 50 + 50 * Math.sin(angle) };
    });
  }, [status.agents]);

  const coreState: CoreState = !status.online
    ? 'offline'
    : voiceBridgeActive
    ? voiceBridgeState === 'idle'
      ? 'awake'
      : voiceBridgeState
    : recording
    ? 'listening'
    : speaking
    ? 'speaking'
    : busy || transcribing
    ? 'thinking'
    : 'awake';

  // Real per-agent status: 'a' (busy) if a queued/running job names this
  // agent right now, 'r' (needs attention) if a self-diagnosis issue names
  // it, else 'g' (free). Replaces the old hardcoded "READY" on every row,
  // which never reflected whether an agent was actually doing anything.
  function agentDot(agentId: string, name: string): 'g' | 'a' | 'r' {
    const busy = status.jobs.some(j => j.agent_id === agentId && (j.status === 'running' || j.status === 'queued'));
    if (busy) return 'a';
    const flagged = health.issueTitles.some(t => t.toUpperCase().includes(name.toUpperCase()));
    if (flagged) return 'r';
    return 'g';
  }
  const DOT_VALUE: Record<'g' | 'a' | 'r', string> = { g: 'FREE', a: 'BUSY', r: 'CHECK' };

  // Left-panel status rows
  const leftStats = status.agents.slice(0, 5).map(a => {
    const dot = agentDot(a.id, a.name);
    return { label: a.name.toUpperCase().slice(0, 8), value: DOT_VALUE[dot], dot };
  });

  // Last ONE reply shown on the landing screen (avoids IIFE inside JSX)
  const lastOneReply = [...lines].reverse().find(l => l.role === 'one' && l.text.trim());
  // Last 5 spoken replies for the glass chat window (frontend-only, from local
  // conversation state). Empty => the window stays hidden and the area is blank.
  const oneReplies = lines.filter(l => l.role === 'one' && l.text.trim()).slice(-5);

  // Real activity % -- obsidian note growth, same number the ring's activity
  // line surfaces. Not a fabricated metric, just the one number both spots
  // legitimately have.
  const neuralPct = Math.min(100, Math.round(status.obsidian.notes / 3));

  // Right-panel metric rows
  const rightMetrics: { label: string; value: string; dot: 'g' | 'a' | 'r' }[] = [
    { label: 'NEURAL',   value: `${neuralPct}%`,                                  dot: status.online ? 'g' : 'r' },
    { label: 'AGENTS',   value: `${status.agents.length} / ${status.agents.length}`, dot: status.agents.length > 0 ? 'g' : 'r' },
    { label: 'MEMORIES', value: `${status.obsidian.notes}`,                       dot: status.online ? 'g' : 'r' },
    { label: 'LISTEN',   value: voiceBridgeActive ? 'ON' : 'OFF',                 dot: voiceBridgeActive ? 'g' : 'a' },
    { label: 'HEALTH',   value: health.status === 'healthy' ? 'OK'
                              : health.status === 'attention' ? `${health.issues} ISSUE${health.issues === 1 ? '' : 'S'}`
                              : health.status === 'critical' ? 'CRITICAL' : '—',
                         dot: health.status === 'healthy' ? 'g' : health.status === 'critical' ? 'r' : 'a' },
    { label: 'SESSIONS', value: !cdpSessions.known ? '—' : cdpSessions.bad ? `${cdpSessions.bad} LOGGED OUT` : `${cdpSessions.total} OK`,
                         dot: !cdpSessions.known ? 'a' : cdpSessions.bad ? 'r' : 'g' },
    { label: 'CORE',     value: status.online ? 'ONLINE' : 'OFFLINE',             dot: status.online ? 'g' : 'r' },
  ];

  return (
    <main className="one-shell one-focus-mode">
      <div className="one-grid" />

      <section className="one-focus-stage">
        {/* ── Top header ── */}
        <header className="jarvis-pg-header" aria-hidden="true">
          <div className="jarvis-pg-header-line" />
          <span>J · A · R · V · I · S &nbsp;&nbsp; I N T E R F A C E</span>
          <div className="jarvis-pg-header-line" />
        </header>

        {/* ── Three-column main ── */}
        <div className="jarvis-pg-main">
          {/* Left status panel */}
          <aside className="jarvis-pg-panel jarvis-pg-panel--left" aria-label="System status">
            <div className="jarvis-pg-panel-label">SYSTEM STATUS</div>
            {leftStats.map((item, i) => (
              <div key={i} className="jarvis-pg-bar-row">
                <span className={`jarvis-pg-dot jarvis-pg-dot--${item.dot}`} />
                <div className="jarvis-pg-bar-row-head">
                  <span>{item.label}</span>
                  <strong>{item.value}</strong>
                </div>
              </div>
            ))}
            <div className="jarvis-pg-radar" aria-hidden="true">
              <div className="jarvis-pg-radar-sweep" />
              {status.agents.slice(0, 6).map((_, i) => (
                <span
                  key={i}
                  className="jarvis-pg-radar-blip"
                  style={{
                    top: `${50 - 36 * Math.sin((i / 6) * Math.PI * 2)}%`,
                    left: `${50 + 36 * Math.cos((i / 6) * Math.PI * 2)}%`,
                    animationDelay: `${i * 0.4}s`,
                  }}
                />
              ))}
              <span className="jarvis-pg-radar-label">PROXIMITY</span>
            </div>
          </aside>

          {/* Centre orb */}
          <div className="jarvis-pg-orb-wrap">
            <div className="jarvis-pg-core-label" aria-hidden="true">LOCAL CORE</div>
            <JarvisCore
              state={coreState}
              memories={status.obsidian.notes}
              activityPct={neuralPct}
              // Ring-click STT (startRecording/stopRecording/transcribe) is
              // disabled per request, 2026-08-11 -- backed up in
              // _backup_2026-08-11_voice_layer_cleanup/, functions left
              // intact below in case it's re-enabled. The ring now drives
              // JARVIS Voice Mode instead, the one surviving voice path.
              onTap={() => void toggleVoiceBridge()}
            />
          </div>

          {/* Right metrics panel */}
          <aside className="jarvis-pg-panel jarvis-pg-panel--right" aria-label="System metrics">
            <div className="jarvis-pg-panel-label">TELEMETRY</div>
            {rightMetrics.map((item, i) => (
              <div key={i} className="jarvis-pg-bar-row jarvis-pg-bar-row--right">
                <span className={`jarvis-pg-dot jarvis-pg-dot--${item.dot}`} />
                <div className="jarvis-pg-bar-row-head">
                  <strong>{item.value}</strong>
                  <span>{item.label}</span>
                </div>
              </div>
            ))}
            <div className="jarvis-pg-power" aria-hidden="true">
              <div className="jarvis-pg-power-label">POWER DISTRIBUTION</div>
              <div className="jarvis-pg-power-bars">
                {Array.from({ length: 14 }).map((_, i) => (
                  <span
                    key={i}
                    className="jarvis-pg-power-bar"
                    style={{
                      height: `${20 + Math.abs(Math.sin(i * 1.7)) * 70}%`,
                      animationDelay: `${i * 0.09}s`,
                    }}
                  />
                ))}
              </div>
            </div>
          </aside>
        </div>

        {/* ── 6D glass chat window — pops forward when ONE speaks, holds the
             last 5 replies. Hidden entirely until there's something to show, so
             the area is just blank HUD background otherwise. ── */}
        {oneReplies.length > 0 && (
          <div className={`one-glass-chat${glassVisible ? ' show' : ''}`} aria-live="polite" aria-label="ONE conversation">
            <span className="one-glass-tail" aria-hidden="true" />
            <div className="one-glass-sheen" aria-hidden="true" />
            <div className="one-glass-head">
              <span className={`one-glass-dot${busy ? ' speaking' : ''}`} />
              <span className="one-glass-title">ONE</span>
              <span className="one-glass-sub">{busy ? 'SPEAKING' : 'TRANSMISSION'}</span>
            </div>
            <div className="one-glass-body">
              {oneReplies.map((line, i) => (
                <p
                  key={`${i}-${line.text.slice(0, 12)}`}
                  className={`one-glass-msg${i === oneReplies.length - 1 ? ' latest' : ''}`}
                >
                  {line.text}
                </p>
              ))}
            </div>
          </div>
        )}

        {/* ── Telemetry readout — one live line, no repeat ── */}
        <div className="jarvis-telemetry-stream" aria-hidden="true">
          <span className="jarvis-telemetry-tag">TELEMETRY</span>
          <span
            className="jarvis-telemetry-live-dot"
            style={status.online ? undefined : { background: 'var(--dot-r)', boxShadow: '0 0 5px var(--dot-r)' }}
          />
          <div className="jarvis-telemetry-track">
            <span>
              {`core:${status.online ? 'online' : 'offline'} · ${status.agents.length} agents · ${status.obsidian.notes} memories · listening on ${voiceBridgeActive ? 'live voice' : 'tap'}`}
            </span>
          </div>
        </div>

        {/* ── Live response strip — shows ONE's last reply on the landing screen ── */}
        {/* Bottom strip now shows only live status — ONE's reply text moved to
            the 6D glass chat window above. */}
        <div className="jarvis-live-output" aria-live="polite" aria-atomic="false">
          {transcribing && <div className="jarvis-live-status">◆ TRANSCRIBING...</div>}
          {busy && !transcribing && <div className="jarvis-live-status">◆ PROCESSING...</div>}
        </div>

        {/* ── Inline command bar ── */}
        <div className="jarvis-cmd-row">
          {/* Ring-click STT disabled 2026-08-11 -- same mechanism as the
              ring's old onTap, backed up in
              _backup_2026-08-11_voice_layer_cleanup/. Always disabled
              rather than removed so it can come back with one flag flip. */}
          <button
            className="jarvis-cmd-mic-btn"
            onClick={() => void toggleVoiceBridge()}
            disabled={!status.online}
            title="Use JARVIS Voice Mode instead"
          >
            <Sparkles size={17} />
          </button>
          <input
            className="jarvis-cmd-field"
            value={command}
            onChange={(e) => setCommand(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter') void sendCommand(); }}
            placeholder={status.online ? 'Ask ONE anything...' : 'Start ONE to continue'}
            disabled={!status.online || busy}
            autoComplete="off"
            spellCheck={false}
          />
          <button
            className="jarvis-cmd-go"
            onClick={() => void sendCommand()}
            disabled={!command.trim() || busy || !status.online}
            title="Send"
          >
            <Send size={15} />
          </button>
        </div>

        {/* ── Footer ── */}
        <footer className="jarvis-pg-footer">
          <div className="jarvis-pg-hint" aria-hidden="true">TAP CORE TO SPEAK</div>
          {/* Always Listening fully removed 2026-08-11 (backed up in
              _backup_2026-08-11_voice_layer_cleanup/) -- JARVIS Voice Mode
              below is the only live voice path now. */}
          <button
            type="button"
            className={`one-listen-toggle one-voice-bridge-toggle ${voiceBridgeActive ? 'on' : ''}`}
            title={
              voiceBridgeActive
                ? 'End the live Deepgram voice session'
                : 'Start a live, real-time voice conversation (Deepgram Voice Agent -- redacted before anything leaves this machine)'
            }
            onClick={() => void toggleVoiceBridge()}
            disabled={!status.online}
          >
            {voiceBridgeActive ? <Square size={16} fill="currentColor" /> : <Sparkles size={18} />}
            <span>{voiceBridgeActive ? `JARVIS MODE - ${voiceBridgeState.toUpperCase()}` : 'JARVIS VOICE MODE'}</span>
          </button>
          {micError && <div className="one-mic-error">{micError}</div>}
          {voiceBridgeError && <div className="one-mic-error">{voiceBridgeError}</div>}
        </footer>
      </section>

      <button
        type="button"
        className={`one-drawer-tab ${drawerOpen ? 'open' : ''}`}
        title={drawerOpen ? 'Hide tracking dashboard' : 'Open tracking dashboard'}
        onClick={() => setDrawerOpen((value) => !value)}
      >
        <ChevronUp size={16} />
        <span>{drawerOpen ? 'HIDE DASHBOARD' : 'TRACKING DASHBOARD'}</span>
      </button>

      <aside className={`one-results-drawer ${drawerOpen ? 'open' : ''}`} aria-hidden={!drawerOpen}>
        <header className="one-header">
          <div className="one-brand">
            <span className={`one-status-dot ${status.online ? 'online' : ''}`} />
            <div><strong>ONE</strong><span>{status.online ? 'LOCAL CORE ONLINE' : 'CORE OFFLINE'}</span></div>
          </div>
          <div className="one-header-actions">
            <span>CLAP + WAKE ARMED</span>
            <span>{activeJobs.length} ACTIVE</span>
            <span className={`one-brain-chip ${modelStatus?.nemotron_ready ? 'nemotron' : ''}`}>
              {(modelStatus?.engine || 'ollama').toUpperCase()} | {status.model}
            </span>
            <button title={voiceEnabled ? 'Mute ONE' : 'Enable ONE voice'} onClick={() => setVoiceEnabled((value) => !value)}>
              {voiceEnabled ? <Volume2 size={18} /> : <VolumeX size={18} />}
            </button>
            <button title="Connect memory" onClick={() => setMemoryOpen(true)}><Database size={18} /></button>
            <a title="Open ONE UNIVERSE" href="http://127.0.0.1:8420/" target="one-universe" rel="noreferrer"><Rocket size={18} /></a>
            <a title="Advanced system console" href="/?advanced=1"><Settings2 size={18} /></a>
          </div>
        </header>

        <section className="one-operations one-brain-board">
          <div className="one-operations-head">
            <div><div className="one-panel-label">ONE MODEL ROUTING</div><strong>ACTIVE BRAIN AND SPECIALIST BACKENDS</strong></div>
            <span className="one-alfa-mrr">
              {modelStatus?.nemotron_ready ? 'Nemotron ready' : 'Local/default brain'} | {modelStatus?.engine || 'ollama'}
            </span>
          </div>
          <div className="one-brain-grid">
            <div>
              <span>Router</span>
              <strong>{modelStatus?.router_model || status.model}</strong>
              <small>{modelStatus?.engine || 'ollama'} / {modelStatus?.agent || 'react'}</small>
            </div>
            <div>
              <span>Nemotron</span>
              <strong>{modelStatus?.nemotron_model || 'Not selected'}</strong>
              <small>{modelStatus?.nvidia?.api_key_configured ? modelStatus.nvidia.host : 'NVIDIA key not configured'}</small>
            </div>
            <div>
              <span>Media</span>
              <strong>gpt-image-1 + fal/Leonardo</strong>
              <small>IA tools stay separate from text brain</small>
            </div>
          </div>
          <div className="one-route-map">
            {(modelStatus?.route_map || []).map((route) => (
              <article key={route.scope}>
                <span>{route.scope.replace(/_/g, ' ')}</span>
                <strong>{route.model}</strong>
                <small>{route.engine}</small>
              </article>
            ))}
          </div>
        </section>

        <section className="one-operations one-credential-launcher">
          <div className="one-operations-head">
            <div><div className="one-panel-label">CREDENTIALS</div><strong>VAULT MANAGER</strong></div>
            <span className="one-alfa-mrr">{credentialVault.count} saved | values hidden</span>
          </div>
          <div className="one-credential-launch-card">
            <div>
              <Wallet size={16} />
              <span title={credentialVault.path}>{credentialVault.exists ? 'Local credential vault active' : 'Credential vault file not found'}</span>
            </div>
            <a href="/credentials" target="_blank" rel="noreferrer">
              <ExternalLink size={13} /> Open Vault
            </a>
          </div>
          <div className="one-credential-launch-card">
            <div>
              <Wallet size={16} />
              <span>{!cdpSessions.known ? 'CDP sessions: not checked yet' : cdpSessions.bad ? `CDP sessions: ${cdpSessions.bad} logged out` : `CDP sessions: all ${cdpSessions.total} OK`}</span>
            </div>
            <a href="/sessions" target="_blank" rel="noreferrer">
              <ExternalLink size={13} /> Open Sessions
            </a>
          </div>
        </section>

        <section className="one-stage">
          <div className={`one-memory-universe ${memoryFlash ? 'memory-writing' : ''}`}>
            <div className="one-graph-summary">
              <span>LIVE MEMORY</span>
              <strong>{memoryUniverse.nodes.length} NODES</strong>
              <small>{memoryUniverse.edges.length} SYNAPSES</small>
            </div>
            <div className="one-graph-legend" aria-label="Memory graph legend">
              <span><i className="folder" />Areas</span>
              <span><i className="note" />Memories</span>
              <span><i className="conversation" />Conversations</span>
            </div>
            <svg className="one-neural-links" viewBox="0 0 800 800" role="img" aria-label="ONE connected Obsidian memory graph">
              <defs>
                <linearGradient id="one-synapse" x1="0" y1="0" x2="1" y2="1">
                  <stop offset="0" stopColor="#28d7ff" stopOpacity=".12" />
                  <stop offset=".5" stopColor="#6fe7ff" stopOpacity=".75" />
                  <stop offset="1" stopColor="#675cff" stopOpacity=".12" />
                </linearGradient>
                <radialGradient id="memory-node-glow">
                  <stop offset="0" stopColor="#dffcff" />
                  <stop offset=".4" stopColor="#58d8ff" />
                  <stop offset="1" stopColor="#126386" />
                </radialGradient>
              </defs>
              <circle className="memory-field outer" cx="400" cy="400" r="302" />
              <circle className="memory-field middle" cx="400" cy="400" r="222" />
              <circle className="memory-field inner" cx="400" cy="400" r="134" />
              {memoryUniverse.nodes.filter((node) => node.kind === 'folder').map((node) => (
                <line key={`core-${node.id}`} className="core-link" x1="400" y1="400" x2={node.x} y2={node.y} />
              ))}
              {memoryUniverse.edges.map((edge, index) => (
                <g key={`${edge.source}-${edge.target}-${index}`}>
                  <line className={`graph-edge ${edge.kind}`} x1={edge.sourceNode.x} y1={edge.sourceNode.y} x2={edge.targetNode.x} y2={edge.targetNode.y} />
                  {index < 18 && <circle className="memory-signal" r="2.4">
                    <animateMotion dur={`${3.4 + (index % 7) * .55}s`} repeatCount="indefinite" path={`M${edge.sourceNode.x},${edge.sourceNode.y} L${edge.targetNode.x},${edge.targetNode.y}`} />
                  </circle>}
                </g>
              ))}
              {memoryUniverse.nodes.map((node) => (
                <g
                  key={node.id}
                  className={`graph-node ${node.kind} ${selectedMemory?.id === node.id ? 'selected' : ''}`}
                  transform={`translate(${node.x} ${node.y})`}
                  onClick={() => {
                    setSelectedMemory(node);
                    setCommand(`Search my Obsidian for ${node.title}`);
                  }}
                  role="button"
                  tabIndex={0}
                >
                  <title>{`${node.title}\n${node.preview}`}</title>
                  <circle r={node.kind === 'folder' ? 7 : node.kind === 'note' ? 5 : 3.2} />
                  {(node.kind === 'folder' || (node.kind === 'note' && node.weight > 2)) && <text y="-10">{node.title.slice(0, 18)}</text>}
                </g>
              ))}
            </svg>
            <svg className="one-agent-links" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
              <defs>
                <linearGradient id="one-spoke" x1="0" y1="0" x2="1" y2="1">
                  <stop offset="0" stopColor="#ffd166" stopOpacity=".05" />
                  <stop offset=".55" stopColor="#ffd166" stopOpacity=".5" />
                  <stop offset="1" stopColor="#58d8ff" stopOpacity=".75" />
                </linearGradient>
              </defs>
              {agentSpokes.map(({ agent, x, y }) => (
                <g key={agent.id}>
                  <line className="agent-spoke" x1="50" y1="50" x2={x} y2={y} vectorEffect="non-scaling-stroke" />
                  <circle className="agent-spoke-pulse" r="1.1" vectorEffect="non-scaling-stroke">
                    <animateMotion dur="2.6s" repeatCount="indefinite" path={`M50,50 L${x},${y}`} />
                  </circle>
                </g>
              ))}
            </svg>
            {status.agents.map((agent, index) => {
              const Icon = agentIcon(agent);
              return (
                <button
                  key={agent.id}
                  className="one-agent-node"
                  style={{ '--agent-index': index, '--agent-count': status.agents.length } as CSSProperties}
                  title={agent.role}
                  onClick={() => setCommand(`Activate ${agent.name} to plan `)}
                >
                  <span>{Icon ? <Icon size={18} strokeWidth={1.6} /> : agent.name.slice(0, 1)}</span>
                  <strong>{agent.name}</strong>
                </button>
              );
            })}
            {selectedMemory && (
              <div className="one-memory-inspector">
                <button title="Close memory detail" onClick={() => setSelectedMemory(null)}><X size={13} /></button>
                <span>{selectedMemory.kind}</span>
                <strong>{selectedMemory.title}</strong>
                <p>{selectedMemory.preview || selectedMemory.path}</p>
              </div>
            )}
            <div className={`one-memory-write ${memoryFlash ? 'visible' : ''}`}>MEMORY CONSOLIDATED</div>
          </div>

          <aside className="one-conversation" aria-live="polite">
            <div className="one-panel-label">LIVE CHANNEL</div>
            <div className="one-lines">
              {lines.map((line, index) => (
                <div className={`one-line ${line.role}`} key={`${line.role}-${index}`}>
                  <span>{line.role === 'one' ? 'ONE' : 'YOU'}</span>
                  <p>{line.text}</p>
                </div>
              ))}
            </div>
            <div className="one-mic-controls">
              <select value={selectedDeviceId} onChange={(event) => chooseAudioDevice(event.target.value)} aria-label="Microphone input">
                <option value="">Browser default microphone</option>
                {audioDevices.map((device) => <option key={device.deviceId} value={device.deviceId}>{device.label}</option>)}
              </select>
              <div className="one-level" title="Live microphone level"><i style={{ width: `${micLevel}%` }} /></div>
              <button title="Refresh microphone list" onClick={() => void refreshAudioDevices()}><RefreshCw size={14} /></button>
            </div>

            {/* Typing fallback -- JARVIS Voice Mode handles voice now, so
                this lives tucked in the drawer instead of sitting in front
                of the orb. Ring-click STT disabled 2026-08-11, backed up in
                _backup_2026-08-11_voice_layer_cleanup/. */}
            <div className="one-command-bar">
              <button
                className="one-mic"
                title="Use JARVIS Voice Mode instead"
                onClick={() => void toggleVoiceBridge()}
                disabled={!status.online}
              >
                <Sparkles size={22} />
              </button>
              <input
                value={command}
                onChange={(event) => setCommand(event.target.value)}
                onKeyDown={(event) => { if (event.key === 'Enter') void sendCommand(); }}
                placeholder={status.online ? 'Or type a command...' : 'Start ONE to continue'}
                disabled={!status.online}
              />
              <button className="one-send" title="Send command" onClick={() => void sendCommand()} disabled={!command.trim() || busy}>
                <Send size={20} />
              </button>
            </div>
          </aside>
        </section>

        <section className="one-operations one-agent-operations">
        <div className="one-operations-head">
          <div><div className="one-panel-label">AGENT OPERATIONS</div><strong>NEURAL ACTIVITY</strong></div>
          <div className="one-memory-health"><Database size={16} /><span>{status.obsidian.notes} permanent memories</span><i className={status.obsidian.connected ? 'online' : ''} /></div>
        </div>
        <div className="one-job-strip">
          {!latestJobs.length && <p>No missions yet. Activate an agent by voice.</p>}
          {latestJobs.map((job) => (
            <article key={job.id} className={job.status}>
              {/* Show the agent's DISPLAY name, not its internal key. Several
                  agents' keys are legacy and don't match what they're called:
                  "ia" is IRIS, "jobhunt" is DAEDALUS. Rendering the raw key
                  made a dispatch to IRIS show up as "IA" (reported live
                  2026-08-15). The execution grid below already did this
                  correctly via agent.name; this strip was the odd one out. */}
              <div>
                <strong>{status.agents.find((a) => a.id === job.agent_id)?.name ?? job.agent_id.toUpperCase()}</strong>
                <span>{job.status}</span>
                {(job.status === 'running' || job.status === 'queued') && (
                  <button
                    type="button"
                    className={`one-job-kill${pendingKillJobId === job.id ? ' confirm' : ''}`}
                    title={pendingKillJobId === job.id ? 'Click again to confirm' : 'Cancel this stuck/running job'}
                    onClick={() => handleKillClick(job.id)}
                  >
                    {pendingKillJobId === job.id ? 'Confirm?' : 'Kill'}
                  </button>
                )}
                {job.status === 'awaiting_upload' && (
                  <button
                    type="button"
                    className="one-job-upload"
                    title="Confirm you uploaded this book to kdp.amazon.com by hand, and hand it to PEITHO"
                    disabled={confirmingUploadJobId === job.id}
                    onClick={() => openUploadDialog(job.id)}
                  >
                    {confirmingUploadJobId === job.id ? 'Confirming…' : 'Mark Uploaded'}
                  </button>
                )}
              </div>
              <p>{job.task}</p>
              {jobTiming(job) && <small className="one-job-time">{jobTiming(job)}</small>}
              {jobResult(job) && <small className="one-alfa-result">{jobResult(job)}</small>}
              <div className="one-progress"><i style={{ width: `${job.progress}%` }} /></div>
              {job.error && <em>{job.error}</em>}
            </article>
          ))}
        </div>
        <div className="one-agent-execution-grid">
          {!agentExecutionSections.length && <p>No agent execution history yet.</p>}
          {agentExecutionSections.map(({ agent, jobs }) => (
            <article key={agent.id} className="one-agent-execution">
              <div className="one-agent-execution-head">
                <div>
                  <span>{agent.name}</span>
                  <strong>{agent.role}</strong>
                </div>
                <i className={jobs.some((job) => job.status === 'running' || job.status === 'queued') ? 'online' : ''} />
              </div>
              {jobs.map((job) => (
                <div key={job.id} className={`one-agent-run ${job.status}`}>
                  <div>
                    <strong>{job.mode}</strong>
                    <span>{job.status}</span>
                    {(job.status === 'running' || job.status === 'queued') && (
                      <button
                        type="button"
                        className={`one-job-kill${pendingKillJobId === job.id ? ' confirm' : ''}`}
                        title={pendingKillJobId === job.id ? 'Click again to confirm' : 'Cancel this stuck/running job'}
                        onClick={() => handleKillClick(job.id)}
                      >
                        {pendingKillJobId === job.id ? 'Confirm?' : 'Kill'}
                      </button>
                    )}
                    {job.status === 'awaiting_upload' && (
                      <button
                        type="button"
                        className="one-job-upload"
                        title="Confirm you uploaded this book to kdp.amazon.com by hand, and hand it to PEITHO"
                        disabled={confirmingUploadJobId === job.id}
                        onClick={() => openUploadDialog(job.id)}
                      >
                        {confirmingUploadJobId === job.id ? 'Confirming…' : 'Mark Uploaded'}
                      </button>
                    )}
                  </div>
                  <p>{job.task}</p>
                  {jobTiming(job) && <small className="one-job-time">{jobTiming(job)}</small>}
                  {jobResult(job) && <small>{jobResult(job)}</small>}
                  {job.error && <em>{job.error}</em>}
                </div>
              ))}
            </article>
          ))}
        </div>
      </section>

      <section className="one-operations one-publishing-floor">
        <div className="one-operations-head">
          <div>
            <div className="one-panel-label">FLOOR 05 · PUBLISHING</div>
            <strong>BOOK-TO-MARKET FLOW</strong>
          </div>
          <span className="one-publishing-policy"><ShieldCheck size={15} /> OLYMPUS controls external release</span>
        </div>
        <div className="one-publishing-flow" aria-label="Publishing floor execution flow">
          {publishingFlow.map((step, index) => {
            const Icon = step.icon;
            return (
              <div className="one-publishing-step-wrap" key={step.id}>
                <article className={`one-publishing-step ${step.state}`}>
                  <div className="one-publishing-step-icon"><Icon size={18} /></div>
                  <div>
                    <span>{step.label}</span>
                    <strong>{step.name}</strong>
                    <small>{step.detail}</small>
                  </div>
                  <i aria-label={step.state} title={step.state} />
                </article>
                {index < publishingFlow.length - 1 && <div className="one-publishing-link" aria-hidden="true"><b /></div>}
              </div>
            );
          })}
        </div>
        <div className="one-publishing-legend">
          <span><i className="active" /> executing</span>
          <span><i className="gate" /> approval / owner input</span>
          <span><i className="complete" /> handed forward</span>
          <span><i className="failed" /> needs attention</span>
        </div>
      </section>

      <section className="one-operations one-trigger-board">
        <div className="one-operations-head">
          <div>
            <div className="one-panel-label">AUTONOMOUS OPERATIONS</div>
            <strong>SCHEDULED TRIGGERS</strong>
          </div>
          <span className="one-trigger-owner"><CalendarClock size={15} /> ONE-company owns the clock</span>
        </div>
        <div className="one-trigger-summary">
          <div><span>Configured</span><strong>{companyTriggers.length}</strong></div>
          <div><span>Active</span><strong>{companyTriggers.filter((trigger) => Boolean(trigger.enabled)).length}</strong></div>
          <div><span>LAO role</span><strong>Executor only</strong></div>
          <div><span>Recent fires</span><strong>{triggerFires.length}</strong></div>
        </div>
        {triggerMessage && <p className="one-trigger-message" role="status">{triggerMessage}</p>}
        <div className="one-trigger-list">
          {!companyTriggers.length && <p>No ONE-company triggers configured.</p>}
          {companyTriggers.map((trigger) => {
            const busyAction = triggerAction?.startsWith(`${trigger.id}:`);
            const lastFire = triggerFires.find((fire) => fire.trigger_id === trigger.id);
            return (
              <article key={trigger.id} className={trigger.enabled ? 'active' : 'disabled'}>
                <div className="one-trigger-main">
                  <i aria-hidden="true" />
                  <div>
                    <strong>{trigger.name}</strong>
                    <span>{trigger.agent_id.toUpperCase()} · {trigger.cron_expression || 'interval'} · {trigger.timezone}</span>
                  </div>
                  <b>{trigger.enabled ? 'ACTIVE' : 'DISABLED'}</b>
                </div>
                <div className="one-trigger-timing">
                  <span>Next run</span>
                  <strong>{new Date(trigger.next_fire_epoch * 1000).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })}</strong>
                  <span>Last</span>
                  <strong>{lastFire ? `${lastFire.outcome}${lastFire.job_id ? ` · ${lastFire.job_id.slice(0, 12)}` : ''}` : 'Not fired by ONE yet'}</strong>
                </div>
                <div className="one-trigger-actions">
                  <button type="button" disabled={busyAction} onClick={() => void updateCompanyTrigger(trigger, trigger.enabled ? 'disable' : 'enable')}>
                    {trigger.enabled ? 'Disable' : 'Enable'}
                  </button>
                  <button type="button" className="primary" disabled={busyAction || !trigger.enabled} onClick={() => void updateCompanyTrigger(trigger, 'fire')}>
                    Run now
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      </section>

      <PostForgeBoard />

      <section className="one-operations one-jobhunt-board">
        <div className="one-operations-head">
          <div><div className="one-panel-label">JOBHUNT APPLICATION PIPELINE</div><strong>QA / PRODUCT OWNER TRACTION BOARD</strong></div>
          <span className="one-alfa-mrr">{jobhuntBoard.summary.tracked} tracked | {jobhuntBoard.summary.draft_ready} ready for review</span>
        </div>
        <div className="one-revenue-summary one-jobhunt-summary">
          <div><span>Tracked roles</span><strong>{jobhuntBoard.summary.tracked.toLocaleString()}</strong></div>
          <div><span>Resume drafts</span><strong>{jobhuntBoard.summary.draft_ready.toLocaleString()}</strong></div>
          <div><span>Email drafts</span><strong>{jobhuntBoard.summary.email_drafts_ready.toLocaleString()}</strong></div>
          <div><span>Apply queue</span><strong>{jobhuntBoard.summary.not_applied.toLocaleString()}</strong></div>
        </div>
        <p className="one-jobhunt-note">
          Autonomous work: ingest alerts/JDs, review fit, create resume notes, prepare outreach, and record audit trail. Apply/send stays review-gated for account safety.
        </p>
        <div className="one-jobhunt-list">
          {!jobhuntBoard.applications.length && <p>No applications tracked yet. Add LinkedIn/Naukri/Gmail alert text into the JOBHUNT inbox, then run JOBHUNT.</p>}
          {jobhuntBoard.applications.map((item) => (
            <article key={item.opportunity_id} className="one-jobhunt-card">
              <div className="one-jobhunt-card-head">
                <div>
                  <strong>{item.role || 'Unknown role'}</strong>
                  <span>{item.company || 'Unknown company'} | {item.location || 'Location unknown'} | fit {item.fit_score || '0'}/100</span>
                </div>
                <span>{item.status.replace(/_/g, ' ')}</span>
              </div>
              <div className="one-jobhunt-stages">
                <small>Resume: {item.resume_version ? 'notes ready' : 'pending'}</small>
                <small>Email: {item.email_status.replace(/_/g, ' ')}</small>
                <small>Apply: {item.applied_status.replace(/_/g, ' ')}</small>
              </div>
              <p>{item.next_action}</p>
              <div className="one-jobhunt-actions">
                {item.job_url && <a href={item.job_url} target="_blank" rel="noreferrer">Open job <ExternalLink size={12} /></a>}
                {item.brief_path && <span title={item.brief_path}>Brief saved</span>}
                {item.resume_notes_path && <span title={item.resume_notes_path}>Resume notes saved</span>}
              </div>
            </article>
          ))}
        </div>
      </section>

      </aside>
      {memoryOpen && (
        <div className="one-modal-backdrop" onMouseDown={() => setMemoryOpen(false)}>
          <section className="one-memory-modal" onMouseDown={(event) => event.stopPropagation()}>
            <button className="one-modal-close" title="Close" onClick={() => setMemoryOpen(false)}><X size={20} /></button>
            <Database size={28} />
            <div className="one-panel-label">LOCAL MEMORY</div>
            <h2>Connect Obsidian</h2>
            <p>ONE searches your Markdown notes locally. Nothing is uploaded.</p>
            <label>Vault folder path</label>
            <input value={vaultPath} onChange={(event) => setVaultPath(event.target.value)} placeholder="C:\Users\pc\Documents\ONE Vault" />
            <button className="one-primary" onClick={() => void connectObsidian()}>Connect vault</button>
            {memoryMessage && <small>{memoryMessage}</small>}
            {status.obsidian.connected && <small>{status.obsidian.notes} notes active</small>}
            <a href="obsidian://open" target="_blank" rel="noreferrer">Open Obsidian <ExternalLink size={14} /></a>
          </section>
        </div>
      )}
      {uploadJobId && (
        <div className="one-modal-backdrop" onMouseDown={() => setUploadJobId(null)}>
          <section className="one-memory-modal" onMouseDown={(event) => event.stopPropagation()}>
            <button className="one-modal-close" title="Close" onClick={() => setUploadJobId(null)}><X size={20} /></button>
            <div className="one-panel-label">KDP LISTING EVIDENCE</div>
            <h2>Confirm the upload</h2>
            <p>
              Marketplace, plus the ASIN or the Amazon listing URL. This is what marks the
              book live and hands it to PEITHO, so it is recorded rather than assumed.
            </p>
            <label>Marketplace</label>
            <input
              value={uploadForm.marketplace}
              onChange={(event) => setUploadForm((f) => ({ ...f, marketplace: event.target.value }))}
              placeholder="IN"
            />
            <label>ASIN</label>
            <input
              value={uploadForm.asin}
              onChange={(event) => setUploadForm((f) => ({ ...f, asin: event.target.value }))}
              placeholder="10 letters/digits"
            />
            <label>Amazon listing URL</label>
            <input
              value={uploadForm.listing_url}
              onChange={(event) => setUploadForm((f) => ({ ...f, listing_url: event.target.value }))}
              placeholder="https://www.amazon.in/dp/..."
            />
            <button
              className="one-primary"
              disabled={confirmingUploadJobId === uploadJobId}
              onClick={() => void confirmUpload()}
            >
              {confirmingUploadJobId === uploadJobId ? 'Confirming…' : 'Mark uploaded'}
            </button>
            {uploadError && <small style={{ color: '#ff8795' }}>{uploadError}</small>}
          </section>
        </div>
      )}
    </main>
  );
}
