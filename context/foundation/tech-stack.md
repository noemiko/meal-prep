---
starter_id: fastapi
package_manager: uv
project_name: mealpilot-ai
hints:
  language_family: python
  team_size: solo
  deployment_target: fly
  ci_provider: github-actions
  ci_default_flow: auto-deploy-on-merge
  bootstrapper_confidence: first-class
  path_taken: custom
  quality_override: false
  self_check_answers:
    typed: true
    from_official_starter: true
    conventions: true
    docs_current: true
    can_judge_agent: true
  has_auth: true
  has_payments: false
  has_realtime: false
  has_ai: true
  has_background_jobs: false
---

## Why this stack

A solo developer building a 3-week, after-hours MVP whose main goal is learning Python AI engineering (LangGraph agents, RAG, LLM evals) needs every hour spent on the AI core, not on frontend plumbing, so the stack is Python-only: a typed uv project from the FastAPI base (passes all four agent-friendly gates) with a Streamlit UI added as a thin shell over a UI-agnostic agent package. Streamlit is not in the starter registry and is added manually during bootstrap, alongside LangGraph/LangChain, PostgreSQL (with vector search for recipe RAG), Pydantic at boundaries, and Docker; Streamlit's built-in login covers auth and its status/streaming output covers the generation-progress requirement without separate realtime infrastructure. FastAPI plus a Next.js frontend is a deliberate later layer on the same agent core. Django was declined because it fails the typed gate and duplicates the UI role. Deploy targets Fly.io via Docker; GitHub Actions runs tests and LLM evals with auto-deploy on merge.
