"use client";

import React, { useEffect, useState, useRef } from "react";
import {
  FileText,
  FolderOpen,
  GitBranch,
  GitMerge,
  MessageSquare,
  Shield,
  Sparkles,
  Users,
  Download,
  Save,
  Wifi,
  WifiOff,
  CheckCircle2,
  AlertTriangle,
  XCircle,
  Search,
  LogOut,
  Plus,
  History,
  Table,
  Eye,
  RotateCcw,
} from "lucide-react";
import { apiFetch, getToken, setToken, getWsUrl } from "@/lib/api";

interface User {
  id: string;
  name: string;
  email: string;
  role: string;
  firm_id: string;
  firm_name: string;
}

interface Matter {
  id: string;
  name: string;
  firm_id: string;
  client_id: string;
  client_name: string;
  my_role: string;
}

interface Block {
  block_id: string;
  type: "heading" | "paragraph" | "bullet_list" | "numbered_list";
  level?: number;
  text: string;
  runs?: { text: string; bold: boolean; italic: boolean }[];
}

const TEST_ACCOUNTS = [
  { name: "Maya Sen", role: "Partner · Mehta & Rao", email: "maya@mehtarao.example" },
  { name: "Arjun Rao", role: "Editor · Mehta & Rao", email: "arjun@mehtarao.example" },
  { name: "Nisha Verma", role: "Editor · Sahyadri only", email: "nisha@mehtarao.example" },
  { name: "Kabir Das", role: "Reviewer · Sahyadri only", email: "kabir@reviewer.example" },
  { name: "Leena Shah", role: "Partner · Iyer & Menon", email: "leena@iyermenon.example" },
];

function IndusClauseLogo({ className = "w-10 h-10" }: { className?: string }) {
  return (
    <img
      src="/indus-clause-logo.jpg"
      alt="Indus Clause Symbol"
      className={`${className} object-contain shrink-0 mix-blend-multiply`}
    />
  );
}

export default function PramaanWorkspace() {
  const [user, setUser] = useState<User | null>(null);
  const [email, setEmail] = useState("maya@mehtarao.example");
  const [password, setPassword] = useState("Pramaan2027!");
  const [authError, setAuthError] = useState("");
  const [showGooglePicker, setShowGooglePicker] = useState(false);
  const [toast, setToast] = useState<{ type: "info" | "warning" | "error"; message: string } | null>(null);
  const [showNewBranchInput, setShowNewBranchInput] = useState(false);
  const [newBranchName, setNewBranchName] = useState("");
  const [showNewFolderInput, setShowNewFolderInput] = useState(false);
  const [newFolderName, setNewFolderName] = useState("");

  const [matters, setMatters] = useState<Matter[]>([]);
  const [activeMatter, setActiveMatter] = useState<Matter | null>(null);
  const [documents, setDocuments] = useState<any[]>([]);
  const [sources, setSources] = useState<any[]>([]);
  const [activeDoc, setActiveDoc] = useState<any | null>(null);
  const [branches, setBranches] = useState<any[]>([]);
  const [activeBranchId, setActiveBranchId] = useState<string>("");
  const [headRevisionId, setHeadRevisionId] = useState<string>("");
  const [blocks, setBlocks] = useState<Block[]>([]);
  const [revisions, setRevisions] = useState<any[]>([]);

  const [saveStatus, setSaveStatus] = useState<"Saved" | "Saving..." | "Offline (unsent)" | "Access Revoked" | "Conflict">("Saved");
  const [isOffline, setIsOffline] = useState(false);
  const [offlineQueue, setOfflineQueue] = useState<any[]>([]);
  const [presence, setPresence] = useState<{ user_id: string; name: string }[]>([]);

  const [rightTab, setRightTab] = useState<"evidence" | "comments" | "source" | "ai" | "history">("evidence");
  const [evidence, setEvidence] = useState<any[]>([]);
  const [comments, setComments] = useState<any[]>([]);
  const [sourcePreview, setSourcePreview] = useState<any | null>(null);
  const [aiRequests, setAiRequests] = useState<any[]>([]);
  const [contexts, setContexts] = useState<any[]>([]);
  const [selectedBlockId, setSelectedBlockId] = useState<string>("");
  const [aiInstruction, setAiInstruction] = useState("Make this clause clearer without changing the liability amount.");
  const [newCommentBody, setNewCommentBody] = useState("");

  const [viewMode, setViewMode] = useState<"hub" | "editor" | "merge" | "team">("editor");
  const [lite3d, setLite3d] = useState(false);
  const [members, setMembers] = useState<any[]>([]);
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteToken, setInviteToken] = useState("");

  const [mergeSourceBranch, setMergeSourceBranch] = useState("");
  const [mergeTargetBranch, setMergeTargetBranch] = useState("");
  const [activeMR, setActiveMR] = useState<any | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<any | null>(null);

  const wsRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    const tok = getToken();
    if (tok) {
      apiFetch("/api/auth/me")
        .then((u) => {
          setUser(u);
          loadMatters();
        })
        .catch(() => setToken(null));
    }
  }, []);

  const handleLogin = async (e?: React.FormEvent, overrideEmail?: string) => {
    if (e) e.preventDefault();
    setAuthError("");
    const targetEmail = (overrideEmail || email).trim();
    if (!targetEmail || !targetEmail.includes("@")) {
      setAuthError("Please enter a valid email address.");
      return;
    }
    if (!password || password.length < 6) {
      setAuthError("Password must be at least 6 characters.");
      return;
    }
    try {
      const res = await apiFetch("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ email: targetEmail, password }),
      });
      setToken(res.access_token);
      setUser(res.user);
      setSaveStatus("Saved");
      await loadMatters();
    } catch (err: any) {
      setAuthError(err.detail || "Login failed");
    }
  };

  const handleLogout = () => {
    setToken(null);
    setUser(null);
    setMatters([]);
    setActiveMatter(null);
    setActiveDoc(null);
    if (wsRef.current) wsRef.current.close();
  };

  const loadMatters = async () => {
    const ms = await apiFetch("/api/matters");
    setMatters(ms);
    if (ms.length > 0) {
      selectMatter(ms[0]);
    }
  };

  const selectMatter = async (m: Matter) => {
    setActiveMatter(m);
    setViewMode("editor");
    const [docs, srcs, evd, ctxs, aiReqs] = await Promise.all([
      apiFetch(`/api/matters/${m.id}/documents`),
      apiFetch(`/api/matters/${m.id}/sources`),
      apiFetch(`/api/matters/${m.id}/evidence`),
      apiFetch(`/api/matters/${m.id}/contexts`),
      apiFetch(`/api/matters/${m.id}/ai/requests`),
    ]);
    setDocuments(docs);
    setSources(srcs);
    setEvidence(evd);
    setContexts(ctxs);
    setAiRequests(aiReqs);
    if (docs.length > 0) {
      selectDocument(docs[0].id);
    } else {
      setActiveDoc(null);
      setBlocks([]);
    }
  };

  const selectDocument = async (docId: string) => {
    const data = await apiFetch(`/api/documents/${docId}`);
    setActiveDoc(data);
    setBranches(data.branches || []);
    if (data.active_branch_id) {
      selectBranch(docId, data.active_branch_id);
    }
  };

  const selectBranch = async (docId: string, branchId: string) => {
    setActiveBranchId(branchId);
    const data = await apiFetch(`/api/documents/${docId}/branches/${branchId}`);
    setHeadRevisionId(data.head_revision?.id || "");
    setBlocks(data.head_revision?.blocks || []);
    setRevisions(data.revisions || []);
    const cmts = await apiFetch(`/api/documents/${docId}/branches/${branchId}/comments`);
    setComments(cmts);
    connectWs(docId, branchId);
  };

  const connectWs = (docId: string, branchId: string) => {
    if (wsRef.current) wsRef.current.close();
    const tok = getToken();
    if (!tok || isOffline) return;
    const ws = new WebSocket(getWsUrl(docId, branchId, tok));
    ws.onmessage = (event) => {
      const msg = JSON.parse(event.data);
      if (msg.type === "presence") {
        setPresence(msg.users || []);
      } else if (msg.type === "revision_saved" && msg.author_id !== user?.id) {
        setBlocks(msg.blocks || []);
        setHeadRevisionId(msg.revision_id);
      } else if (msg.type === "access_revoked") {
        setSaveStatus("Access Revoked");
        setToast({ type: "error", message: msg.message || "Access revoked. Unsent offline edits were not saved." });
      }
    };
    wsRef.current = ws;
  };

  const handleSave = async (updatedBlocks: Block[] = blocks, note = "Manual save") => {
    if (!activeDoc || !activeBranchId) return;
    const opId = `op-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    const payload = {
      blocks: updatedBlocks,
      change_note: note,
      expected_revision_id: headRevisionId,
      operation_id: opId,
    };

    if (isOffline) {
      setOfflineQueue((q) => [...q, payload]);
      setSaveStatus("Offline (unsent)");
      return;
    }

    setSaveStatus("Saving...");
    try {
      const res = await apiFetch(`/api/documents/${activeDoc.id}/branches/${activeBranchId}/save`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      setHeadRevisionId(res.revision_id);
      setSaveStatus("Saved");
      selectBranch(activeDoc.id, activeBranchId);
    } catch (err: any) {
      if (err.status === 403) {
        setSaveStatus("Access Revoked");
      } else if (err.status === 409) {
        setSaveStatus("Conflict");
        setToast({ type: "warning", message: "Version conflict: Another user updated this branch. Please refresh or branch." });
      }
    }
  };

  const toggleOffline = async () => {
    const next = !isOffline;
    setIsOffline(next);
    if (next) {
      if (wsRef.current) wsRef.current.close();
      setSaveStatus("Offline (unsent)");
    } else {
      if (activeDoc && activeBranchId) connectWs(activeDoc.id, activeBranchId);
      if (offlineQueue.length > 0 && activeDoc && activeBranchId) {
        for (const item of offlineQueue) {
          try {
            const res = await apiFetch(`/api/documents/${activeDoc.id}/branches/${activeBranchId}/save`, {
              method: "POST",
              body: JSON.stringify(item),
            });
            setHeadRevisionId(res.revision_id);
            setSaveStatus("Saved");
          } catch (err: any) {
            if (err.status === 403) {
              setSaveStatus("Access Revoked");
              setToast({ type: "error", message: "Access was revoked while offline. Unsent edits were NOT saved." });
              break;
            } else if (err.status === 409) {
              setSaveStatus("Conflict");
              setToast({ type: "warning", message: "Offline edit conflicted with newer server version." });
            }
          }
        }
        setOfflineQueue([]);
      } else {
        setSaveStatus("Saved");
      }
    }
  };

  const handleAddComment = async () => {
    if (!activeDoc || !activeBranchId) return;
    if (!selectedBlockId) {
      setToast({ type: "warning", message: "Please select a clause in the document first." });
      return;
    }
    if (!newCommentBody.trim()) {
      setToast({ type: "warning", message: "Comment text cannot be empty." });
      return;
    }
    const blk = blocks.find((b) => b.block_id === selectedBlockId);
    await apiFetch(`/api/documents/${activeDoc.id}/branches/${activeBranchId}/comments`, {
      method: "POST",
      body: JSON.stringify({
        block_id: selectedBlockId,
        exact_quote: blk?.text || "",
        body: newCommentBody,
      }),
    });
    setNewCommentBody("");
    const cmts = await apiFetch(`/api/documents/${activeDoc.id}/branches/${activeBranchId}/comments`);
    setComments(cmts);
  };

  const handleAiRewrite = async () => {
    if (!activeDoc || !activeBranchId || !selectedBlockId) return;
    const blk = blocks.find((b) => b.block_id === selectedBlockId);
    if (!blk) return;
    const res = await apiFetch("/api/ai/rewrite", {
      method: "POST",
      body: JSON.stringify({
        document_id: activeDoc.id,
        branch_id: activeBranchId,
        block_id: blk.block_id,
        selection_text: blk.text,
        instruction: aiInstruction,
        context_ids: contexts.map((c) => c.id),
      }),
    });
    await apiFetch(`/api/ai/requests/${res.id}/deliver`, {
      method: "POST",
      body: JSON.stringify({}),
    });
    if (activeMatter) {
      const aiReqs = await apiFetch(`/api/matters/${activeMatter.id}/ai/requests`);
      setAiRequests(aiReqs);
    }
    setRightTab("ai");
  };

  const handleAcceptAi = async (reqId: string) => {
    try {
      await apiFetch(`/api/ai/requests/${reqId}/accept`, { method: "POST" });
      if (activeDoc && activeBranchId) selectBranch(activeDoc.id, activeBranchId);
      if (activeMatter) {
        const aiReqs = await apiFetch(`/api/matters/${activeMatter.id}/ai/requests`);
        setAiRequests(aiReqs);
      }
    } catch (err: any) {
      setToast({ type: "error", message: err.detail || "Could not apply AI suggestion" });
    }
  };

  const handleDownloadDocx = async () => {
    if (!activeDoc || !activeBranchId) return;
    try {
      const apiBase = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";
      const tok = getToken();
      const res = await fetch(`${apiBase}/api/documents/${activeDoc.id}/branches/${activeBranchId}/export-docx`, {
        headers: tok ? { Authorization: `Bearer ${tok}` } : {},
      });
      if (!res.ok) {
        setToast({ type: "error", message: "Failed to export DOCX." });
        return;
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${activeDoc.title.replace(/\s+/g, "_")}.docx`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch {
      setToast({ type: "error", message: "Error downloading DOCX." });
    }
  };

  const handleCreateBranch = async () => {
    if (!activeDoc) return;
    const trimmed = newBranchName.trim();
    if (!trimmed) {
      setToast({ type: "warning", message: "Branch name cannot be empty." });
      return;
    }
    if (/\s/.test(trimmed)) {
      setToast({ type: "warning", message: "Branch name cannot contain spaces (use hyphens)." });
      return;
    }
    const br = await apiFetch(`/api/documents/${activeDoc.id}/branches`, {
      method: "POST",
      body: JSON.stringify({ name: trimmed, from_branch_id: activeBranchId }),
    });
    setNewBranchName("");
    setShowNewBranchInput(false);
    await selectDocument(activeDoc.id);
    selectBranch(activeDoc.id, br.id);
  };

  const openTeamConsole = async () => {
    if (!activeMatter) return;
    const m = await apiFetch(`/api/matters/${activeMatter.id}/members`);
    setMembers(m);
    setViewMode("team");
  };

  const handleCreateMR = async () => {
    if (!activeDoc) return;
    if (!mergeSourceBranch || !mergeTargetBranch) {
      setToast({ type: "warning", message: "Please select both a source branch and a target branch." });
      return;
    }
    if (mergeSourceBranch === mergeTargetBranch) {
      setToast({ type: "warning", message: "Source and target branches must be different." });
      return;
    }
    try {
      const mr = await apiFetch(`/api/documents/${activeDoc.id}/merge-requests`, {
        method: "POST",
        body: JSON.stringify({ source_branch_id: mergeSourceBranch, target_branch_id: mergeTargetBranch }),
      });
      setActiveMR(mr);
    } catch (err: any) {
      setToast({ type: "error", message: err.detail || "Could not preview merge." });
    }
  };

  if (!user) {
    return (
      <div className="min-h-screen bg-white bg-dot-grid flex flex-col">
        {/* Top Landing Bar with soft fade into main section */}
        <nav className="h-20 bg-gradient-to-b from-white via-white/95 to-transparent px-8 flex items-center justify-between">
          <div className="flex items-center gap-4">
            <IndusClauseLogo className="w-14 h-14" />
            <div>
              <span className="font-bold text-xl tracking-wide block leading-none">
                <span className="text-[#1E293B]">INDUS </span>
                <span className="text-[#D45333]">CLAUSE</span>
              </span>
              <span className="text-[11px] tracking-widest text-[#4B5563] block mt-1">EVIDENCE-LINKED DRAFTING &amp; REVIEW</span>
            </div>
          </div>
        </nav>

        {/* Split Hero + Sign-In */}
        <div className="flex-1 max-w-6xl mx-auto w-full px-8 py-12 grid grid-cols-1 lg:grid-cols-12 gap-12 items-center animate-fade-in">
          <div className="lg:col-span-7 space-y-6">
            <h1 className="text-4xl font-semibold tracking-tight text-[#111827] leading-[1.15]">
              Collaborative Legal Drafting, <br />
              <span className="font-serif italic font-normal text-[#4B5563]">Built for Partner Sign-Off.</span>
            </h1>
            <p className="text-sm text-[#4B5563] max-w-lg leading-relaxed">
              Draft bilingual agreements, link clauses to immutable evidence, resolve 3-way branch conflicts with partner-locked approvals, and run AI rewrites with stale-draft protection.
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 pt-2">
              <div className="p-3.5 rounded-lg border border-[#E5E7EB] bg-white">
                <Shield className="w-4 h-4 text-[#111827] mb-2" />
                <p className="text-xs font-semibold text-[#111827]">Firm &amp; Case RBAC</p>
                <p className="text-[11px] text-[#6B7280] mt-0.5">Instant revocation across open tabs &amp; WebSockets.</p>
              </div>
              <div className="p-3.5 rounded-lg border border-[#E5E7EB] bg-white">
                <GitMerge className="w-4 h-4 text-[#111827] mb-2" />
                <p className="text-xs font-semibold text-[#111827]">Atomic 3-Way Merge</p>
                <p className="text-[11px] text-[#6B7280] mt-0.5">Dynamic LCA &amp; exact-snapshot approval locks.</p>
              </div>
              <div className="p-3.5 rounded-lg border border-[#E5E7EB] bg-white">
                <Sparkles className="w-4 h-4 text-[#111827] mb-2" />
                <p className="text-xs font-semibold text-[#111827]">Safe AI Rewrites</p>
                <p className="text-[11px] text-[#6B7280] mt-0.5">Rejects stale, cancelled, or duplicate replies.</p>
              </div>
            </div>
          </div>

          <div className="lg:col-span-5">
            <div className="w-full bg-white border border-[#E5E7EB] rounded-xl p-6 shadow-sm">
              <h2 className="text-base font-semibold text-[#111827] mb-1">Sign in to Workspace</h2>
              <p className="text-xs text-[#6B7280] mb-5">Enter your firm email and password to continue.</p>

              <form onSubmit={(e) => handleLogin(e)} className="space-y-3">
                <div>
                  <label className="block text-xs font-medium text-[#4B5563] mb-1">Email</label>
                  <input
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    className="w-full px-3 py-2 text-sm border border-[#E5E7EB] rounded-md bg-white focus:outline-none focus:border-[#111827] transition-colors"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-[#4B5563] mb-1">Password</label>
                  <input
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="w-full px-3 py-2 text-sm border border-[#E5E7EB] rounded-md bg-white focus:outline-none focus:border-[#111827] transition-colors"
                  />
                </div>
                {authError && <p className="text-xs text-[#B91C1C]">{authError}</p>}
                <button
                  type="submit"
                  className="w-full py-2 px-4 bg-[#111827] text-white text-sm font-medium rounded-md hover:bg-black transition-colors cursor-pointer"
                >
                  Sign In
                </button>
              </form>

              <div className="mt-3">
                <button
                  type="button"
                  onClick={() => setShowGooglePicker(!showGooglePicker)}
                  className="w-full py-2 px-4 bg-white border border-[#E5E7EB] text-[#111827] text-sm font-medium rounded-md hover:bg-[#F8F9FA] transition-colors flex items-center justify-center gap-2 cursor-pointer"
                >
                  <svg className="w-4 h-4" viewBox="0 0 24 24">
                    <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" />
                    <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" />
                    <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z" />
                    <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z" />
                  </svg>
                  Continue with Google
                </button>

                {showGooglePicker && (
                  <div className="mt-2 p-2.5 border border-[#E5E7EB] rounded-md bg-[#F8F9FA] space-y-1.5 animate-fade-in">
                    <p className="text-[11px] font-medium text-[#4B5563]">Select an account:</p>
                    {TEST_ACCOUNTS.map((acc) => (
                      <button
                        key={acc.email}
                        type="button"
                        onClick={() => {
                          setShowGooglePicker(false);
                          setEmail(acc.email);
                          handleLogin(undefined, acc.email);
                        }}
                        className="w-full text-left px-2.5 py-1.5 text-xs bg-white border border-[#E5E7EB] rounded hover:border-[#111827] flex justify-between items-center cursor-pointer"
                      >
                        <span className="font-medium text-[#111827]">{acc.name}</span>
                        <span className="text-[#6B7280] text-[11px]">{acc.role}</span>
                      </button>
                    ))}
                  </div>
                )}
              </div>

              <div className="mt-5 pt-4 border-t border-[#E5E7EB]">
                <p className="text-xs font-medium text-[#4B5563] mb-2">Quick Logins</p>
                <div className="space-y-1.5">
                  {TEST_ACCOUNTS.map((acc) => (
                    <button
                      key={acc.email}
                      type="button"
                      onClick={() => {
                        setEmail(acc.email);
                        handleLogin(undefined, acc.email);
                      }}
                      className="w-full text-left px-3 py-1.5 text-xs border border-[#E5E7EB] rounded-md hover:bg-[#F8F9FA] hover:border-[#D1D5DB] transition-all flex justify-between items-center cursor-pointer"
                    >
                      <span className="font-medium text-[#111827]">{acc.name}</span>
                      <span className="text-[#6B7280]">{acc.role}</span>
                    </button>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="h-screen flex flex-col bg-white text-[#111827] overflow-hidden">
      {/* Top Header */}
      <header className="h-12 border-b border-[#E5E7EB] bg-white px-4 flex items-center justify-between shrink-0">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2.5">
            <IndusClauseLogo className="w-9 h-9" />
            <span className="font-bold text-sm tracking-wide">
              <span className="text-[#1E293B]">INDUS </span>
              <span className="text-[#D45333]">CLAUSE</span>
            </span>
          </div>
          <span className="text-[#E5E7EB]">/</span>
          <span className="text-xs text-[#6B7280]">{user.firm_name}</span>
          {activeMatter && (
            <>
              <span className="text-[#E5E7EB]">/</span>
              <span className="text-xs font-medium text-[#111827]">{activeMatter.name}</span>
              <span className="text-[11px] px-2 py-0.5 rounded-full bg-[#F1F3F5] text-[#4B5563]">
                {activeMatter.my_role}
              </span>
            </>
          )}
        </div>

        <div className="flex items-center gap-3">
          {/* Presence */}
          <div className="flex items-center gap-1.5">
            {presence.map((p) => (
              <span
                key={p.user_id}
                title={`${p.name} (Online)`}
                className="px-2 h-6 rounded-full bg-[#F1F3F5] border border-[#E5E7EB] text-[#111827] text-[11px] flex items-center gap-1.5 font-medium"
              >
                <span className="w-1.5 h-1.5 rounded-full bg-[#0F766E]" />
                {p.name}
              </span>
            ))}
          </div>

          {/* Save Status Pill */}
          <span
            className={`text-xs px-2.5 py-0.5 rounded-full font-medium flex items-center gap-1 ${
              saveStatus === "Saved"
                ? "bg-[#ECFDF5] text-[#0F766E]"
                : saveStatus === "Access Revoked" || saveStatus === "Conflict"
                ? "bg-[#FEF2F2] text-[#B91C1C]"
                : "bg-[#FFFBEB] text-[#B45309]"
            }`}
          >
            {saveStatus === "Saved" ? <CheckCircle2 className="w-3 h-3" /> : <AlertTriangle className="w-3 h-3" />}
            {saveStatus}
          </span>

          <button
            onClick={toggleOffline}
            className="text-xs px-2.5 py-1 border border-[#E5E7EB] rounded hover:bg-[#F8F9FA] flex items-center gap-1 cursor-pointer"
          >
            {isOffline ? <WifiOff className="w-3.5 h-3.5 text-[#B45309]" /> : <Wifi className="w-3.5 h-3.5 text-[#0F766E]" />}
            {isOffline ? "Go Online" : "Simulate Offline"}
          </button>

          <button
            onClick={handleLogout}
            className="text-xs text-[#6B7280] hover:text-[#111827] flex items-center gap-1 cursor-pointer"
          >
            <LogOut className="w-3.5 h-3.5" />
            {user.name}
          </button>
        </div>
      </header>

      {toast && (
        <div
          className={`px-4 py-2 text-xs flex items-center justify-between border-b border-[#E5E7EB] ${
            toast.type === "error"
              ? "bg-[#FEF2F2] text-[#B91C1C]"
              : toast.type === "warning"
              ? "bg-[#FFFBEB] text-[#B45309]"
              : "bg-[#ECFDF5] text-[#0F766E]"
          }`}
        >
          <span>{toast.message}</span>
          <button onClick={() => setToast(null)} className="underline cursor-pointer">
            Dismiss
          </button>
        </div>
      )}

      <div className="flex-1 flex overflow-hidden">
        {/* Left Sidebar */}
        <aside className="w-64 border-r border-[#E5E7EB] bg-[#F8F9FA] flex flex-col shrink-0 overflow-y-auto">
          <div className="p-3 border-b border-[#E5E7EB]">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-[#6B7280] mb-2">Permitted Cases</p>
            <div className="space-y-1">
              {matters.map((m) => (
                <button
                  key={m.id}
                  onClick={() => selectMatter(m)}
                  className={`w-full text-left px-2.5 py-1.5 rounded text-xs font-medium cursor-pointer ${
                    activeMatter?.id === m.id ? "bg-[#111827] text-white" : "text-[#111827] hover:bg-[#F1F3F5]"
                  }`}
                >
                  {m.name}
                </button>
              ))}
            </div>
          </div>

          {/* Case Search */}
          {activeMatter && (
            <div className="p-3 border-b border-[#E5E7EB]">
              <div className="flex items-center gap-1.5 bg-white border border-[#E5E7EB] rounded px-2 py-1">
                <Search className="w-3.5 h-3.5 text-[#6B7280]" />
                <input
                  type="text"
                  placeholder="Search case..."
                  value={searchQuery}
                  onChange={async (e) => {
                    setSearchQuery(e.target.value);
                    if (e.target.value.trim()) {
                      const res = await apiFetch(`/api/matters/${activeMatter.id}/search?q=${encodeURIComponent(e.target.value)}`);
                      setSearchResults(res);
                    } else {
                      setSearchResults(null);
                    }
                  }}
                  className="w-full text-xs focus:outline-none"
                />
              </div>
              {searchResults && (
                <div className="mt-2 text-xs space-y-1">
                  {searchResults.sources.map((s: any) => (
                    <div key={s.id} className="text-[#4B5563] truncate">• {s.filename}</div>
                  ))}
                  {searchResults.sources.length === 0 && <div className="text-[#6B7280]">No matches</div>}
                </div>
              )}
            </div>
          )}

          {/* Documents & Sources */}
          <div className="p-3 flex-1 overflow-y-auto space-y-4">
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-wider text-[#6B7280] mb-1.5">
                {activeMatter?.my_role === "invited_reviewer" ? "Case Drafts (Read-Only)" : "Editable Drafts"}
              </p>
              <div className="space-y-1">
                {documents.map((d) => (
                  <button
                    key={d.id}
                    onClick={() => {
                      setViewMode("editor");
                      selectDocument(d.id);
                    }}
                    className={`w-full text-left px-2 py-1.5 rounded text-xs flex items-center gap-2 cursor-pointer ${
                      activeDoc?.id === d.id && viewMode === "editor" ? "bg-[#F1F3F5] font-medium" : "hover:bg-[#F1F3F5]"
                    }`}
                  >
                    <FileText className="w-3.5 h-3.5 text-[#4B5563] shrink-0" />
                    <span className="truncate">{d.title}</span>
                  </button>
                ))}
              </div>
            </div>

            <div>
              <div className="flex items-center justify-between mb-1.5">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-[#6B7280]">Source Files</p>
                {activeMatter && activeMatter.my_role !== "invited_reviewer" && (
                  <div className="flex items-center gap-1.5">
                    <button
                      onClick={() => setShowNewFolderInput(!showNewFolderInput)}
                      className="text-[10px] px-1.5 py-0.5 border border-[#E5E7EB] rounded bg-white hover:bg-[#F1F3F5] cursor-pointer"
                    >
                      + Folder
                    </button>
                    <label className="text-[10px] px-1.5 py-0.5 bg-[#111827] text-white rounded hover:bg-black cursor-pointer">
                      Upload
                      <input
                        type="file"
                        accept=".docx,.pdf,.txt"
                        className="hidden"
                        onChange={async (e) => {
                          const f = e.target.files?.[0];
                          if (!f || !activeMatter) return;
                          const fd = new FormData();
                          fd.append("file", f);
                          try {
                            await apiFetch(`/api/matters/${activeMatter.id}/sources/upload`, {
                              method: "POST",
                              body: fd,
                            });
                            setToast({ type: "info", message: `Uploaded ${f.name}` });
                            selectMatter(activeMatter);
                          } catch (err: any) {
                            setToast({ type: "error", message: err.detail || "Upload failed" });
                          }
                          e.target.value = "";
                        }}
                      />
                    </label>
                  </div>
                )}
              </div>
              {showNewFolderInput && activeMatter && (
                <div className="flex items-center gap-1 mb-2">
                  <input
                    type="text"
                    placeholder="Folder name"
                    value={newFolderName}
                    onChange={(e) => setNewFolderName(e.target.value)}
                    className="flex-1 text-xs border border-[#E5E7EB] rounded px-2 py-1 bg-white focus:outline-none focus:border-[#111827]"
                  />
                  <button
                    onClick={async () => {
                      if (!newFolderName.trim()) {
                        setToast({ type: "warning", message: "Folder name cannot be empty." });
                        return;
                      }
                      await apiFetch(`/api/matters/${activeMatter.id}/folders`, {
                        method: "POST",
                        body: JSON.stringify({ name: newFolderName.trim() }),
                      });
                      setNewFolderName("");
                      setShowNewFolderInput(false);
                      setToast({ type: "info", message: "Folder created." });
                    }}
                    className="text-[10px] px-2 py-1 bg-[#111827] text-white rounded cursor-pointer"
                  >
                    Add
                  </button>
                </div>
              )}
              <div className="space-y-1">
                {sources.map((s) => (
                  <button
                    key={s.id}
                    onClick={async () => {
                      const prev = await apiFetch(`/api/sources/${s.id}/preview`);
                      setSourcePreview(prev);
                      setRightTab("source");
                    }}
                    className="w-full text-left px-2 py-1 rounded text-xs text-[#4B5563] hover:bg-[#F1F3F5] flex items-center gap-2 cursor-pointer"
                  >
                    <FolderOpen className="w-3.5 h-3.5 shrink-0" />
                    <span className="truncate">{s.filename}</span>
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Navigation */}
          <div className="p-3 border-t border-[#E5E7EB] space-y-1">
            <button
              onClick={() => setViewMode("hub")}
              className="w-full text-left px-2.5 py-1.5 rounded text-xs font-medium hover:bg-[#F1F3F5] flex items-center gap-2 cursor-pointer"
            >
              <Shield className="w-3.5 h-3.5" />
              Matter Hub & 3D Graph
            </button>
            <button
              onClick={() => setViewMode("merge")}
              className="w-full text-left px-2.5 py-1.5 rounded text-xs font-medium hover:bg-[#F1F3F5] flex items-center gap-2 cursor-pointer"
            >
              <GitMerge className="w-3.5 h-3.5" />
              Branch & Merge Review
            </button>
            <button
              onClick={openTeamConsole}
              className="w-full text-left px-2.5 py-1.5 rounded text-xs font-medium hover:bg-[#F1F3F5] flex items-center gap-2 cursor-pointer"
            >
              <Users className="w-3.5 h-3.5" />
              Case Team & Access
            </button>
          </div>
        </aside>

        {/* Main Content */}
        {viewMode === "hub" && (
          <main className="flex-1 p-6 overflow-y-auto space-y-6 bg-[#FFFFFF]">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-base font-semibold text-[#111827]">Executive Matter Hub</h2>
                <p className="text-xs text-[#6B7280]">
                  Interactive 3D Matter, Branch & Evidence Graph ({activeMatter?.name || "Select a matter"})
                </p>
              </div>
              <button
                onClick={() => setLite3d(!lite3d)}
                className="px-3 py-1.5 text-xs border border-[#E5E7EB] rounded hover:bg-[#F8F9FA] cursor-pointer"
              >
                {lite3d ? "Enable 3D Graph" : "Pause / Lite 3D"}
              </button>
            </div>

            {!lite3d ? (
              <div className="border border-[#E5E7EB] rounded-lg bg-[#F8F9FA] p-6">
                <svg viewBox="0 0 720 260" className="w-full h-64">
                  {/* Edges */}
                  <line x1="120" y1="130" x2="320" y2="70" stroke="#CBD5E1" strokeWidth="1.5" />
                  <line x1="120" y1="130" x2="320" y2="190" stroke="#CBD5E1" strokeWidth="1.5" />
                  <line x1="320" y1="70" x2="540" y2="70" stroke="#0F766E" strokeWidth="1.5" strokeDasharray="4 2" />
                  <line x1="320" y1="190" x2="540" y2="190" stroke="#B45309" strokeWidth="1.5" strokeDasharray="4 2" />
                  {/* Matter Node */}
                  <g className="cursor-pointer" onClick={() => setViewMode("editor")}>
                    <circle cx="120" cy="130" r="36" fill="#111827" />
                    <text x="120" y="134" textAnchor="middle" fill="#FFFFFF" fontSize="11" fontWeight="600">
                      {activeMatter?.id || "MATTER"}
                    </text>
                  </g>
                  {/* Branch Nodes */}
                  <g
                    className="cursor-pointer"
                    onClick={() => {
                      if (activeDoc && branches[0]) {
                        selectBranch(activeDoc.id, branches[0].id);
                        setViewMode("editor");
                      }
                    }}
                  >
                    <rect x="260" y="45" width="120" height="46" rx="8" fill="#FFFFFF" stroke="#111827" strokeWidth="1.5" />
                    <text x="320" y="72" textAnchor="middle" fill="#111827" fontSize="11" fontWeight="500">
                      {branches[0]?.name || "main"}
                    </text>
                  </g>
                  <g
                    className="cursor-pointer"
                    onClick={() => {
                      if (activeDoc && branches[1]) {
                        selectBranch(activeDoc.id, branches[1].id);
                        setViewMode("editor");
                      } else {
                        setViewMode("merge");
                      }
                    }}
                  >
                    <rect x="260" y="165" width="120" height="46" rx="8" fill="#FFFFFF" stroke="#E5E7EB" />
                    <text x="320" y="192" textAnchor="middle" fill="#111827" fontSize="11" fontWeight="500">
                      {branches[1]?.name || "Create branch"}
                    </text>
                  </g>
                  {/* Evidence & AI Nodes */}
                  <g
                    className="cursor-pointer"
                    onClick={() => {
                      setRightTab("evidence");
                      setViewMode("editor");
                    }}
                  >
                    <rect x="540" y="45" width="140" height="46" rx="8" fill="#ECFDF5" stroke="#0F766E" />
                    <text x="610" y="72" textAnchor="middle" fill="#0F766E" fontSize="11" fontWeight="500">
                      {evidence.length} Evidence Links
                    </text>
                  </g>
                  <g
                    className="cursor-pointer"
                    onClick={() => {
                      setRightTab("ai");
                      setViewMode("editor");
                    }}
                  >
                    <rect x="540" y="165" width="140" height="46" rx="8" fill="#FFFBEB" stroke="#B45309" />
                    <text x="610" y="192" textAnchor="middle" fill="#B45309" fontSize="11" fontWeight="500">
                      {aiRequests.length} AI Proposals
                    </text>
                  </g>
                </svg>
              </div>
            ) : (
              <div className="border border-[#E5E7EB] rounded-lg p-4 bg-[#F8F9FA] text-xs text-[#4B5563]">
                2D Lite Mode active: {documents.length} editable drafts, {sources.length} encrypted sources, {evidence.length} evidence items.
              </div>
            )}
          </main>
        )}

        {viewMode === "editor" && (
          <main className="flex-1 flex overflow-hidden">
            {/* Center Editor Canvas */}
            <div className="flex-1 flex flex-col overflow-hidden">
              {/* Editor Toolbar */}
              <div className="h-11 border-b border-[#E5E7EB] px-4 flex items-center justify-between bg-white shrink-0">
                <div className="flex items-center gap-2">
                  <GitBranch className="w-3.5 h-3.5 text-[#6B7280]" />
                  <select
                    value={activeBranchId}
                    onChange={(e) => activeDoc && selectBranch(activeDoc.id, e.target.value)}
                    className="text-xs border border-[#E5E7EB] rounded px-2 py-1 bg-white"
                  >
                    {branches.map((b) => (
                      <option key={b.id} value={b.id}>{b.name}</option>
                    ))}
                  </select>
                  {activeMatter?.my_role !== "invited_reviewer" && (
                    !showNewBranchInput ? (
                      <button
                        onClick={() => setShowNewBranchInput(true)}
                        className="text-xs px-2 py-1 border border-[#E5E7EB] rounded hover:bg-[#F8F9FA] flex items-center gap-1 cursor-pointer"
                      >
                        <Plus className="w-3 h-3" /> Branch
                      </button>
                    ) : (
                      <div className="flex items-center gap-1">
                        <input
                          type="text"
                          placeholder="branch-name"
                          value={newBranchName}
                          onChange={(e) => setNewBranchName(e.target.value)}
                          className="text-xs border border-[#E5E7EB] rounded px-2 py-1 w-28 focus:outline-none focus:border-[#111827]"
                        />
                        <button
                          onClick={handleCreateBranch}
                          className="text-xs px-2 py-1 bg-[#111827] text-white rounded cursor-pointer"
                        >
                          Create
                        </button>
                        <button
                          onClick={() => setShowNewBranchInput(false)}
                          className="text-xs px-1.5 py-1 text-[#6B7280] cursor-pointer"
                        >
                          Cancel
                        </button>
                      </div>
                    )
                  )}
                </div>

                <div className="flex items-center gap-2">
                  {activeMatter?.my_role !== "invited_reviewer" && (
                    <button
                      onClick={() => handleSave()}
                      className="text-xs px-3 py-1 bg-[#111827] text-white rounded hover:bg-black flex items-center gap-1 cursor-pointer"
                    >
                      <Save className="w-3.5 h-3.5" /> Save Revision
                    </button>
                  )}
                  {activeDoc && activeBranchId && (
                    <button
                      onClick={handleDownloadDocx}
                      className="text-xs px-2.5 py-1 border border-[#E5E7EB] rounded hover:bg-[#F8F9FA] flex items-center gap-1 cursor-pointer"
                    >
                      <Download className="w-3.5 h-3.5" /> DOCX
                    </button>
                  )}
                </div>
              </div>

              {/* Document Paper Canvas */}
              <div className="flex-1 overflow-y-auto bg-[#F8F9FA] py-8 px-6">
                <div className="max-w-3xl mx-auto bg-white border border-[#E5E7EB] rounded-lg shadow-xs px-12 py-10 space-y-2">
                  {activeDoc && (
                    <div className="pb-4 mb-4 border-b border-[#E5E7EB] flex items-center justify-between">
                      <h1 className="text-lg font-serif font-semibold text-[#111827]">{activeDoc.title}</h1>
                      <span className="text-[11px] text-[#6B7280]">Latest saved draft</span>
                    </div>
                  )}
                  {blocks.map((blk, idx) => {
                    const blockComments = comments.filter((c) => c.block_id === blk.block_id);
                    const isSelected = selectedBlockId === blk.block_id;
                    return (
                      <div
                        key={blk.block_id}
                        id={`block-${blk.block_id}`}
                        onClick={() => setSelectedBlockId(blk.block_id)}
                        className={`group relative pl-3 pr-2 py-1.5 rounded-r transition-all border-l-2 ${
                          isSelected
                            ? "border-[#111827] bg-[#F8F9FA]/70"
                            : "border-transparent hover:border-[#D1D5DB]"
                        }`}
                      >
                        {isSelected && (
                          <div className="flex items-center justify-between mb-1.5">
                            {activeMatter?.my_role !== "invited_reviewer" ? (
                              <div className="flex items-center gap-1">
                                {(["heading", "paragraph", "bullet_list", "numbered_list"] as const).map((t) => (
                                  <button
                                    key={t}
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      const next = [...blocks];
                                      next[idx] = { ...blk, type: t, level: t === "heading" ? 2 : 0 };
                                      setBlocks(next);
                                    }}
                                    className={`px-1.5 py-0.5 text-[10px] rounded border cursor-pointer ${
                                      blk.type === t
                                        ? "bg-[#111827] text-white border-[#111827]"
                                        : "bg-white text-[#4B5563] border-[#E5E7EB] hover:bg-[#F1F3F5]"
                                    }`}
                                  >
                                    {t === "heading" ? "H2" : t === "paragraph" ? "P" : t === "bullet_list" ? "• List" : "1. List"}
                                  </button>
                                ))}
                              </div>
                            ) : (
                              <span className="text-[10px] text-[#6B7280]">Read-only reviewer mode</span>
                            )}
                            <div className="flex items-center gap-1.5">
                              <button
                                onClick={(e) => {
                                  e.stopPropagation();
                                  setRightTab("comments");
                                }}
                                className="px-2 py-0.5 text-[10px] bg-white border border-[#E5E7EB] rounded hover:bg-[#F1F3F5] cursor-pointer"
                              >
                                Comment
                              </button>
                              {activeMatter?.my_role !== "invited_reviewer" && (
                                <button
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    handleAiRewrite();
                                  }}
                                  className="px-2 py-0.5 text-[10px] bg-[#111827] text-white rounded hover:bg-black cursor-pointer"
                                >
                                  AI Rewrite
                                </button>
                              )}
                            </div>
                          </div>
                        )}
                        <div className="flex items-start gap-2">
                          {blk.type === "bullet_list" && <span className="text-sm text-[#4B5563] mt-0.5">•</span>}
                          {blk.type === "numbered_list" && <span className="text-xs font-mono-code text-[#4B5563] mt-1">{idx + 1}.</span>}
                          <textarea
                            readOnly={activeMatter?.my_role === "invited_reviewer"}
                            value={blk.text}
                            onChange={(e) => {
                              const next = [...blocks];
                              next[idx] = { ...blk, text: e.target.value };
                              setBlocks(next);
                            }}
                            rows={Math.max(1, Math.ceil(blk.text.length / 78))}
                            className={`w-full bg-transparent resize-none focus:outline-none ${
                              blk.type === "heading"
                                ? "text-base font-serif font-semibold text-[#111827]"
                                : "text-[15px] leading-relaxed font-serif text-[#111827]"
                            }`}
                          />
                          {blockComments.length > 0 && (
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                setRightTab("comments");
                              }}
                              className="shrink-0 px-1.5 py-0.5 text-[10px] rounded-full bg-[#FFFBEB] text-[#B45309] border border-[#FDE68A] cursor-pointer"
                            >
                              {blockComments.length}
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>

            {/* Right Contextual Rail */}
            <aside className="w-96 border-l border-[#E5E7EB] bg-[#F8F9FA] flex flex-col shrink-0">
              <div className="flex border-b border-[#E5E7EB] bg-white text-xs">
                {[
                  { id: "evidence", label: "Evidence", icon: Table },
                  { id: "comments", label: "Comments", icon: MessageSquare },
                  { id: "source", label: "Source", icon: Eye },
                  { id: "ai", label: "AI", icon: Sparkles },
                  { id: "history", label: "History", icon: History },
                ].map((t) => (
                  <button
                    key={t.id}
                    onClick={() => setRightTab(t.id as any)}
                    className={`flex-1 py-2.5 flex items-center justify-center gap-1 border-b-2 cursor-pointer ${
                      rightTab === t.id ? "border-[#111827] font-medium text-[#111827]" : "border-transparent text-[#6B7280]"
                    }`}
                  >
                    <t.icon className="w-3.5 h-3.5" />
                    {t.label}
                  </button>
                ))}
              </div>

              <div className="flex-1 overflow-y-auto p-4 space-y-3 text-xs">
                {rightTab === "evidence" && (
                  <div className="space-y-3">
                    {evidence.map((ev) => (
                      <div key={ev.id} className="bg-white border border-[#E5E7EB] rounded p-3 space-y-1.5">
                        <div className="flex justify-between items-center">
                          <span className="font-semibold text-[#111827]">{ev.field_label}</span>
                          <span className="px-2 py-0.5 rounded-full text-[10px] bg-[#FFFBEB] text-[#B45309]">
                            {ev.review_status}
                          </span>
                        </div>
                        {ev.source_values.map((sv: any, i: number) => (
                          <div key={i} className="text-[#4B5563] flex items-start justify-between gap-2">
                            <div>
                              <button
                                onClick={async () => {
                                  if (!sv.source_file_id) {
                                    setToast({ type: "warning", message: "Source unavailable" });
                                    return;
                                  }
                                  try {
                                    const prev = await apiFetch(`/api/sources/${sv.source_file_id}/preview`);
                                    setSourcePreview(prev);
                                    setRightTab("source");
                                  } catch {
                                    setToast({ type: "warning", message: "Source unavailable" });
                                  }
                                }}
                                className="font-medium text-[#111827] underline hover:text-[#0F766E] cursor-pointer text-left"
                              >
                                {sv.source_name}
                              </button>{" "}
                              ({sv.clause}): {sv.value}
                            </div>
                            {sv.status && sv.status !== "Active" && (
                              <span className="text-[10px] px-1.5 py-0.5 rounded bg-[#F1F3F5] text-[#6B7280] shrink-0">
                                {sv.status}
                              </span>
                            )}
                          </div>
                        ))}
                        {ev.lawyer_correction && (
                          <div className="mt-1 p-1.5 bg-[#F8F9FA] border border-[#E5E7EB] rounded">
                            <span className="font-medium">Lawyer correction:</span> {ev.lawyer_correction} (Not partner approval)
                          </div>
                        )}
                        {activeMatter && activeMatter.my_role !== "invited_reviewer" && (
                          <div className="flex gap-1.5 pt-1">
                            <input
                              type="text"
                              placeholder="Enter lawyer correction..."
                              id={`corr-${ev.id}`}
                              className="flex-1 text-[11px] border border-[#E5E7EB] rounded px-2 py-1 bg-white focus:outline-none focus:border-[#111827]"
                            />
                            <button
                              onClick={async () => {
                                const el = document.getElementById(`corr-${ev.id}`) as HTMLInputElement | null;
                                const val = el?.value.trim() || "";
                                if (!val) {
                                  setToast({ type: "warning", message: "Correction value cannot be empty." });
                                  return;
                                }
                                await apiFetch(`/api/evidence/${ev.id}/correction`, {
                                  method: "POST",
                                  body: JSON.stringify({ lawyer_correction: val }),
                                });
                                if (el) el.value = "";
                                setEvidence(await apiFetch(`/api/matters/${activeMatter.id}/evidence`));
                                setToast({ type: "info", message: "Lawyer correction saved (not partner approval)." });
                              }}
                              className="px-2 py-1 bg-[#111827] text-white rounded text-[10px] cursor-pointer"
                            >
                              Save
                            </button>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}

                {rightTab === "comments" && (
                  <div className="space-y-3">
                    <div className="bg-white border border-[#E5E7EB] rounded p-2.5 space-y-2">
                      <textarea
                        placeholder={selectedBlockId ? `Comment on ${selectedBlockId}...` : "Select a block first..."}
                        value={newCommentBody}
                        onChange={(e) => setNewCommentBody(e.target.value)}
                        className="w-full text-xs border border-[#E5E7EB] rounded p-1.5 focus:outline-none"
                        rows={2}
                      />
                      <button
                        onClick={handleAddComment}
                        className="px-3 py-1 bg-[#111827] text-white rounded text-xs cursor-pointer"
                      >
                        Add Comment
                      </button>
                    </div>
                    {comments.map((c) => (
                      <div
                        key={c.id}
                        onClick={() => {
                          if (c.location_status === "unresolved") {
                            setToast({ type: "warning", message: "This clause was deleted; comment location is unresolved." });
                            return;
                          }
                          setSelectedBlockId(c.block_id);
                          document.getElementById(`block-${c.block_id}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
                        }}
                        className="bg-white border border-[#E5E7EB] rounded p-3 space-y-1 cursor-pointer hover:border-[#111827] transition-colors"
                      >
                        <div className="flex justify-between">
                          <span className="text-[11px] font-medium text-[#6B7280]">Clause comment</span>
                          <span className={`text-[10px] px-1.5 py-0.5 rounded ${
                            c.location_status === "unresolved" ? "bg-[#FEF2F2] text-[#B91C1C]" : "bg-[#ECFDF5] text-[#0F766E]"
                          }`}>
                            {c.location_status === "unresolved" ? "Location unresolved" : c.status}
                          </span>
                        </div>
                        <p className="text-[#111827]">{c.body}</p>
                      </div>
                    ))}
                  </div>
                )}

                {rightTab === "source" && (
                  <div className="bg-white border border-[#E5E7EB] rounded p-3">
                    {sourcePreview ? (
                      <>
                        <h3 className="font-semibold mb-2">{sourcePreview.filename}</h3>
                        <pre className="whitespace-pre-wrap text-[11px] text-[#4B5563] font-sans">
                          {sourcePreview.extracted_text}
                        </pre>
                      </>
                    ) : (
                      <p className="text-[#6B7280]">Click any source file in the left sidebar to preview it.</p>
                    )}
                  </div>
                )}

                {rightTab === "ai" && (
                  <div className="space-y-3">
                    <div className="bg-white border border-[#E5E7EB] rounded p-3 space-y-2">
                      <p className="font-medium">AI Rewrite (Demo Mode)</p>
                      <input
                        type="text"
                        value={aiInstruction}
                        onChange={(e) => setAiInstruction(e.target.value)}
                        className="w-full border border-[#E5E7EB] rounded px-2 py-1 text-xs"
                      />
                      <button
                        onClick={handleAiRewrite}
                        disabled={!selectedBlockId}
                        className="w-full py-1.5 bg-[#111827] text-white rounded text-xs disabled:opacity-50 cursor-pointer"
                      >
                        Rewrite Selected Block
                      </button>
                    </div>
                    {aiRequests.map((r) => (
                      <div key={r.id} className="bg-white border border-[#E5E7EB] rounded p-3 space-y-1.5">
                        <div className="flex justify-between">
                          <span className="text-[11px] font-medium text-[#4B5563]">AI Rewrite · Attempt {r.attempt_number}</span>
                          <span className="px-1.5 py-0.5 rounded bg-[#F1F3F5] text-[10px]">{r.status}</span>
                        </div>
                        {r.proposed_text && (
                          <p className="text-[#111827] bg-[#F8F9FA] p-2 rounded border border-[#E5E7EB]">{r.proposed_text}</p>
                        )}
                        {r.status === "waiting_for_review" && (
                          <div className="flex gap-2">
                            <button
                              onClick={() => handleAcceptAi(r.id)}
                              className="px-2.5 py-1 bg-[#111827] text-white rounded text-xs cursor-pointer"
                            >
                              Accept
                            </button>
                            <button
                              onClick={async () => {
                                await apiFetch(`/api/ai/requests/${r.id}/reject`, { method: "POST" });
                                if (activeMatter) setAiRequests(await apiFetch(`/api/matters/${activeMatter.id}/ai/requests`));
                              }}
                              className="px-2.5 py-1 border border-[#E5E7EB] rounded text-xs cursor-pointer"
                            >
                              Reject
                            </button>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}

                {rightTab === "history" && (
                  <div className="space-y-2">
                    {revisions.map((r) => (
                      <div key={r.id} className="bg-white border border-[#E5E7EB] rounded p-2.5 space-y-1">
                        <div className="flex justify-between items-center">
                          <span className="text-[11px] font-medium text-[#6B7280]">Saved Version</span>
                          <button
                            onClick={async () => {
                              if (!activeDoc || !activeBranchId) return;
                              try {
                                await apiFetch(`/api/documents/${activeDoc.id}/branches/${activeBranchId}/restore`, {
                                  method: "POST",
                                  body: JSON.stringify({ target_revision_id: r.id }),
                                });
                                await selectBranch(activeDoc.id, activeBranchId);
                                setToast({ type: "info", message: "Restored as a new revision." });
                              } catch (err: any) {
                                setToast({ type: "error", message: err.detail || "Could not restore version." });
                              }
                            }}
                            className="text-[11px] text-[#111827] hover:underline flex items-center gap-1 cursor-pointer"
                          >
                            <RotateCcw className="w-3 h-3" /> Restore
                          </button>
                        </div>
                        <p className="text-[#111827]">{r.change_note}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </aside>
          </main>
        )}

        {viewMode === "merge" && (
          <main className="flex-1 p-6 overflow-y-auto space-y-4">
            <h2 className="text-base font-semibold">Git-Style Branch & Merge Review</h2>
            <div className="flex gap-3 items-center">
              <select
                value={mergeSourceBranch}
                onChange={(e) => setMergeSourceBranch(e.target.value)}
                className="border border-[#E5E7EB] rounded px-3 py-1.5 text-xs"
              >
                <option value="">Select Source Branch</option>
                {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
              </select>
              <span className="text-xs text-[#6B7280]">into</span>
              <select
                value={mergeTargetBranch}
                onChange={(e) => setMergeTargetBranch(e.target.value)}
                className="border border-[#E5E7EB] rounded px-3 py-1.5 text-xs"
              >
                <option value="">Select Target Branch</option>
                {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
              </select>
              <button
                onClick={handleCreateMR}
                className="px-3 py-1.5 bg-[#111827] text-white rounded text-xs cursor-pointer"
              >
                Preview 3-Way Merge
              </button>
            </div>

            {activeMR && (
              <div className="border border-[#E5E7EB] rounded-lg p-4 space-y-3 bg-[#F8F9FA]">
                <div className="flex justify-between items-center">
                  <span className="text-xs font-medium text-[#111827]">Merge Review • Status: {activeMR.status}</span>
                  <div className="flex gap-2">
                    <button
                      onClick={async () => {
                        try {
                          const id = activeMR.merge_request_id || activeMR.id;
                          await apiFetch(`/api/merge-requests/${id}/approve`, { method: "POST", body: JSON.stringify({}) });
                          setActiveMR(await apiFetch(`/api/merge-requests/${id}`));
                          setToast({ type: "info", message: "Partner approval recorded." });
                        } catch (err: any) {
                          setToast({ type: "error", message: err.detail || "Approval failed (Partner role required)." });
                        }
                      }}
                      className="px-3 py-1 bg-[#111827] text-white rounded text-xs cursor-pointer"
                    >
                      Partner Approve
                    </button>
                    <button
                      onClick={async () => {
                        try {
                          const id = activeMR.merge_request_id || activeMR.id;
                          await apiFetch(`/api/merge-requests/${id}/merge`, { method: "POST", body: JSON.stringify({}) });
                          setActiveMR(await apiFetch(`/api/merge-requests/${id}`));
                          setToast({ type: "info", message: "Atomic merge committed successfully." });
                        } catch (err: any) {
                          setToast({ type: "error", message: err.detail || "Merge failed." });
                        }
                      }}
                      className="px-3 py-1 bg-[#0F766E] text-white rounded text-xs cursor-pointer"
                    >
                      Execute Atomic Merge
                    </button>
                  </div>
                </div>
                {activeMR.conflicts?.length > 0 && (
                  <div className="text-xs text-[#B45309] bg-[#FFFBEB] p-2 rounded border border-[#E5E7EB]">
                    {activeMR.conflicts.length} conflict(s) detected.
                  </div>
                )}
              </div>
            )}
          </main>
        )}

        {viewMode === "team" && (
          <main className="flex-1 p-6 overflow-y-auto space-y-4">
            <h2 className="text-base font-semibold">Case Team & Access Console</h2>
            <div className="border border-[#E5E7EB] rounded-lg overflow-hidden">
              <table className="w-full text-xs text-left">
                <thead className="bg-[#F8F9FA] border-b border-[#E5E7EB]">
                  <tr>
                    <th className="p-3">Name</th>
                    <th className="p-3">Email</th>
                    <th className="p-3">Role</th>
                    <th className="p-3">Status</th>
                    <th className="p-3">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {members.map((m) => (
                    <tr key={m.user_id} className="border-b border-[#E5E7EB]">
                      <td className="p-3 font-medium">{m.name}</td>
                      <td className="p-3 text-[#4B5563]">{m.email}</td>
                      <td className="p-3">{m.role}</td>
                      <td className="p-3">
                        <span className={`px-2 py-0.5 rounded-full ${m.is_active ? "bg-[#ECFDF5] text-[#0F766E]" : "bg-[#FEF2F2] text-[#B91C1C]"}`}>
                          {m.is_active ? "Active" : "Revoked"}
                        </span>
                      </td>
                      <td className="p-3">
                        {m.is_active && activeMatter?.my_role === "partner" && m.user_id !== user.id && (
                          <button
                            onClick={async () => {
                              await apiFetch(`/api/matters/${activeMatter.id}/members/${m.user_id}`, { method: "DELETE" });
                              openTeamConsole();
                            }}
                            className="text-[#B91C1C] hover:underline flex items-center gap-1 cursor-pointer"
                          >
                            <XCircle className="w-3.5 h-3.5" /> Revoke
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {activeMatter?.my_role === "partner" && (
              <div className="border border-[#E5E7EB] rounded-lg p-4 space-y-2 max-w-md">
                <p className="text-xs font-semibold">Generate Single-Use Expiring Invite Link</p>
                <div className="flex gap-2">
                  <input
                    type="email"
                    placeholder="reviewer@example.com"
                    value={inviteEmail}
                    onChange={(e) => setInviteEmail(e.target.value)}
                    className="flex-1 border border-[#E5E7EB] rounded px-2.5 py-1 text-xs"
                  />
                  <button
                    onClick={async () => {
                      const res = await apiFetch(`/api/matters/${activeMatter.id}/invitations`, {
                        method: "POST",
                        body: JSON.stringify({ email: inviteEmail, role: "invited_reviewer" }),
                      });
                      setInviteToken(res.token);
                    }}
                    className="px-3 py-1 bg-[#111827] text-white rounded text-xs cursor-pointer"
                  >
                    Create Invite
                  </button>
                </div>
                {inviteToken && (
                  <p className="text-xs font-mono-code bg-[#F8F9FA] p-2 rounded border border-[#E5E7EB] break-all">
                    Token: {inviteToken}
                  </p>
                )}
              </div>
            )}
          </main>
        )}
      </div>
    </div>
  );
}
