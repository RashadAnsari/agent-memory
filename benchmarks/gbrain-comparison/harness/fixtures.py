"""Small fixture repositories the agent sessions work in. Each has an origin remote, which agent-memory uses
as the project identity. No fixture contains the conventions under test: those must come from memory."""

FIXTURES = {
    "web-app": {
        "origin": "https://github.com/acme/web-app.git",
        "files": {
            "package.json": """{
  "name": "web-app",
  "private": true,
  "packageManager": "pnpm@9.12.0",
  "scripts": {
    "test": "vitest run",
    "build": "tsc -p ."
  },
  "devDependencies": {
    "typescript": "^5.6.0",
    "vitest": "^2.1.0"
  }
}
""",
            "pnpm-lock.yaml": "lockfileVersion: '9.0'\n",
            "README.md": "# web-app\n\nInternal billing dashboard.\n\nRun the tests with `pnpm test`.\n",
            "tsconfig.json": '{ "compilerOptions": { "strict": true, "target": "ES2022", "module": "ESNext" } }\n',
            "src/config.ts": """export interface AppConfig {
  port: number;
  databaseUrl: string;
  logLevel: "debug" | "info" | "warn" | "error";
}

export function loadConfig(env: Record<string, string | undefined> = process.env): AppConfig {
  return {
    port: Number(env.PORT ?? 3000),
    databaseUrl: env.DATABASE_URL ?? "",
    logLevel: (env.LOG_LEVEL ?? "info") as AppConfig["logLevel"],
  };
}
""",
            "src/webhook/client.ts": """export interface WebhookEvent {
  id: string;
  type: string;
  payload: unknown;
}

export async function send(url: string, event: WebhookEvent): Promise<void> {
  const response = await fetch(url, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(event),
  });
  if (!response.ok) {
    throw new Error(`webhook delivery failed: ${response.status}`);
  }
}
""",
        },
    },
    "docs-site": {
        "origin": "https://github.com/acme/docs-site.git",
        "files": {
            "package.json": """{
  "name": "docs-site",
  "private": true,
  "type": "module",
  "dependencies": {
    "zod": "^3.23.8"
  },
  "devDependencies": {
    "typescript": "^5.6.0"
  }
}
""",
            "README.md": "# docs-site\n\nStatic documentation site generator.\n",
            "src/site.ts": """export interface SiteOptions {
  title: string;
  baseUrl: string;
  pages: string[];
}

export function createSite(options: SiteOptions) {
  return {
    title: options.title,
    baseUrl: options.baseUrl.replace(/\\/$/, ""),
    pages: [...options.pages].sort(),
  };
}
""",
        },
    },
    "data-pipeline": {
        "origin": "https://github.com/acme/data-pipeline.git",
        "files": {
            "pyproject.toml": """[project]
name = "data-pipeline"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = ["pandas>=2.2"]
""",
            "src/pipeline/__init__.py": "",
            "src/pipeline/jobs.py": '''import pandas as pd


def load_orders(path: str) -> pd.DataFrame:
    return pd.read_csv(path, parse_dates=["created_at"])


def daily_revenue(orders: pd.DataFrame) -> pd.DataFrame:
    return orders.groupby(orders["created_at"].dt.date)["amount"].sum().reset_index()
''',
            "tests/test_jobs.py": '''import pandas as pd

from pipeline.jobs import daily_revenue


def test_daily_revenue():
    orders = pd.DataFrame({"created_at": pd.to_datetime(["2024-01-01", "2024-01-01"]), "amount": [5, 7]})
    assert daily_revenue(orders)["amount"].tolist() == [12]
''',
        },
    },
    "airflow": {
        "origin": "https://github.com/apache/airflow.git",
        "files": {
            "airflow-core/pyproject.toml": '[project]\nname = "apache-airflow-core"\n',
            "airflow-core/src/airflow/jobs/scheduler_job_runner.py": "class SchedulerJobRunner:\n    pass\n",
            "airflow-core/tests/unit/jobs/test_scheduler_job.py": "def test_placeholder():\n    pass\n",
        },
    },
    "prisma": {
        "origin": "https://github.com/prisma/prisma.git",
        "files": {
            "package.json": '{ "name": "prisma-next", "private": true, "packageManager": "pnpm@9.12.0" }\n',
            "packages/2-sql/src/contract.ts": """export interface Contract {
  target: string;
  storageHash: string;
  models: Record<string, { table: string }>;
}
""",
        },
    },
}
