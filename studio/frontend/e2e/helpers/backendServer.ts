import { spawn, spawnSync, type ChildProcess } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
export const FRONTEND_ROOT = path.resolve(__dirname, "..", "..");
export const STUDIO_ROOT = path.resolve(FRONTEND_ROOT, "..");
export const REPO_ROOT = path.resolve(STUDIO_ROOT, "..");
export const BACKEND_ROOT = path.join(STUDIO_ROOT, "backend");
export const SEED_ASSETS_DIR = path.join(BACKEND_ROOT, "seed_assets");
export const FIXTURES_DIR = path.join(BACKEND_ROOT, "tests", "fixtures");
export const SCREENSHOT_DIR = path.join(FRONTEND_ROOT, "e2e-screenshots");

export async function getFreePort(): Promise<number> {
  return await new Promise((resolve, reject) => {
    const server = net.createServer();
    server.unref();
    server.on("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const addr = server.address();
      if (addr && typeof addr === "object") {
        const port = addr.port;
        server.close(() => resolve(port));
      } else {
        reject(new Error("Could not allocate local port"));
      }
    });
  });
}

export class IsolatedStudioServer {
  readonly tmpDir: string;
  readonly dbPath: string;
  readonly uploadsDir: string;
  readonly port: number;
  readonly baseUrl: string;
  private proc: ChildProcess | null = null;
  private logs: string[] = [];

  constructor(port: number) {
    this.tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "wardiq-studio-e2e-"));
    this.dbPath = path.join(this.tmpDir, "studio_e2e.db");
    this.uploadsDir = path.join(this.tmpDir, "uploads");
    fs.mkdirSync(this.uploadsDir, { recursive: true });
    this.port = port;
    this.baseUrl = `http://127.0.0.1:${port}`;
  }

  private buildEnv(): NodeJS.ProcessEnv {
    const repoSrc = path.join(REPO_ROOT, "src");
    const existingPyPath = process.env.PYTHONPATH || "";
    const sep = process.platform === "win32" ? ";" : ":";
    return {
      ...process.env,
      PYTHONPATH: existingPyPath ? `${repoSrc}${sep}${existingPyPath}` : repoSrc,
      WARDIQ_STUDIO_DB_PATH: this.dbPath,
      WARDIQ_STUDIO_STORAGE_BACKEND: "local",
      WARDIQ_STUDIO_STORAGE_DIR: this.uploadsDir,
      WARDIQ_STUDIO_FRONTEND_DIST: path.join(FRONTEND_ROOT, "dist"),
      WARDIQ_STUDIO_SESSION_SECRET: "e2e-isolated-test-secret-pepper",
      WARDIQ_STUDIO_COOKIE_SECURE: "false",
      WARDIQ_STUDIO_COOKIE_SAMESITE: "lax",
      WARDIQ_STUDIO_CORS_ORIGINS: `${this.baseUrl},http://localhost:${this.port}`,
      WARDIQ_STUDIO_LOGIN_RATE_LIMIT_MAX: "25",
      HF_HUB_OFFLINE: process.env.HF_HUB_OFFLINE ?? "1",
      TRANSFORMERS_OFFLINE: process.env.TRANSFORMERS_OFFLINE ?? "1",
    };
  }

  async start(): Promise<void> {
    if (this.proc) return;
    this.logs = [];
    const env = this.buildEnv();
    const proc = spawn(
      "python",
      ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", String(this.port)],
      {
        cwd: BACKEND_ROOT,
        env,
        stdio: ["ignore", "pipe", "pipe"],
      }
    );
    this.proc = proc;
    proc.stdout?.on("data", (chunk) => this.logs.push(chunk.toString()));
    proc.stderr?.on("data", (chunk) => this.logs.push(chunk.toString()));

    const deadline = Date.now() + 45_000;
    while (Date.now() < deadline) {
      if (proc.exitCode !== null) {
        throw new Error(
          `Backend exited early (code ${proc.exitCode}). Logs:\n${this.logs.join("")}`
        );
      }
      try {
        const res = await fetch(`${this.baseUrl}/api/health`);
        if (res.ok) return;
      } catch {
        // retry until ready
      }
      await new Promise((r) => setTimeout(r, 300));
    }
    throw new Error(`Timed out waiting for ${this.baseUrl}/api/health. Logs:\n${this.logs.join("")}`);
  }

  async stop(): Promise<void> {
    const proc = this.proc;
    this.proc = null;
    if (!proc || proc.exitCode !== null) return;

    if (process.platform === "win32" && proc.pid) {
      spawnSync("taskkill", ["/PID", String(proc.pid), "/T", "/F"], { stdio: "ignore" });
    } else {
      proc.kill("SIGTERM");
    }

    await new Promise<void>((resolve) => {
      const timer = setTimeout(resolve, 4000);
      proc.once("exit", () => {
        clearTimeout(timer);
        resolve();
      });
    });
  }

  async restart(): Promise<void> {
    await this.stop();
    await this.start();
  }

  runPythonHelper(code: string): string {
    const res = spawnSync("python", ["-c", code], {
      cwd: BACKEND_ROOT,
      env: this.buildEnv(),
      encoding: "utf-8",
    });
    if (res.status !== 0) {
      throw new Error(`Python helper failed (${res.status}): ${res.stderr || res.stdout}`);
    }
    return (res.stdout || "").trim();
  }

  createAdminAccount(email: string, name: string, password: string): string {
    return this.runPythonHelper(
      `from pathlib import Path; from app.db import StudioDatabase; from app.security import hash_password, normalize_email; ` +
        `db = StudioDatabase(db_path=Path(${JSON.stringify(this.dbPath)}), auto_migrate=True); ` +
        `norm, disp = normalize_email(${JSON.stringify(email)}); ` +
        `u = db.create_user(user_id='usr_e2e_admin', name=${JSON.stringify(name)}, email_normalized=norm, email_display=disp, password_hash=hash_password(${JSON.stringify(password)}), role='admin', account_kind='registered'); ` +
        `print(u['id'])`
    );
  }

  expireSessionsForEmail(email: string): void {
    this.runPythonHelper(
      `import sqlite3; from datetime import datetime, timedelta, timezone; ` +
        `past = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(timespec='microseconds'); ` +
        `conn = sqlite3.connect(${JSON.stringify(this.dbPath)}); ` +
        `conn.execute("UPDATE sessions SET expires_at = ? WHERE user_id IN (SELECT id FROM users WHERE email_normalized = ?)", (past, ${JSON.stringify(email.toLowerCase())})); ` +
        `conn.commit(); conn.close()`
    );
  }

  cleanup(): void {
    try {
      fs.rmSync(this.tmpDir, { recursive: true, force: true });
    } catch {
      // Ignore Windows transient file locks after test completion
    }
  }
}

export function ensureScreenshotDir(): string {
  fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });
  return SCREENSHOT_DIR;
}
