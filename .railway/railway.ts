// Railway infrastructure for Atelier: one project, two services built from this repository.
// Environments: `production` deploys branch `main`, `dev` deploys branch `dev`.
// Secrets never live here: they are set with the Railway CLI and kept with preserve().
// Generated *.up.railway.app domains are not listed here either; they belong to each environment.
import { defineRailway, github, preserve, project, service } from "railway/iac";

const REPO = "sharonahovav/OwnDesign";

export default defineRailway((ctx) => {
  const branch = ctx.isEnvironment("production") ? "main" : "dev";

  const backend = service("backend", {
    source: github(REPO, { branch, rootDirectory: "/backend" }),
    build: {
      builder: "RAILPACK",
      buildEnvironment: "V3",
      watchPatterns: ["/backend/**"],
    },
    deploy: {
      startCommand:
        "sh -c 'exec uvicorn app.main:app --host 0.0.0.0 --port \"${PORT:-8000}\" --proxy-headers --forwarded-allow-ips \"*\"'",
      healthcheckPath: "/health",
      healthcheckTimeout: 60,
      restartPolicyType: "ON_FAILURE",
      restartPolicyMaxRetries: 5,
    },
    replicas: { sfo: 1 },
    env: {
      RAILPACK_PYTHON_VERSION: "3.13",
      // The frontend's https origin in the same environment, resolved by Railway.
      ALLOWED_ORIGINS: "https://${{frontend.RAILWAY_PUBLIC_DOMAIN}}",
      OPENAI_API_KEY: preserve(),
      OPENAI_MODEL: preserve(),
      SUPABASE_URL: preserve(),
      SUPABASE_PUBLISHABLE_KEY: preserve(),
      SUPABASE_SECRET_KEY: preserve(),
    },
  });

  const frontend = service("frontend", {
    source: github(REPO, { branch, rootDirectory: "/frontend" }),
    build: {
      builder: "DOCKERFILE",
      buildEnvironment: "V3",
      dockerfilePath: "Dockerfile",
      watchPatterns: ["/frontend/**"],
    },
    deploy: {
      healthcheckPath: "/",
      healthcheckTimeout: 60,
      restartPolicyType: "ON_FAILURE",
      restartPolicyMaxRetries: 5,
    },
    replicas: { sfo: 1 },
    env: {
      // The backend's https origin in the same environment, resolved by Railway.
      API_URL: "https://${{backend.RAILWAY_PUBLIC_DOMAIN}}",
      SUPABASE_URL: preserve(),
      SUPABASE_PUBLISHABLE_KEY: preserve(),
    },
  });

  return project("Atelier", {
    variables: { managed: true },
    resources: [backend, frontend],
  });
});
