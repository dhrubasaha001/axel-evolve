import sys
import re
from pathlib import Path
from types import ModuleType

# Ensure the project root is importable when this script is run directly.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def agent_name_for_skill(skill_name: str) -> str | None:
    """Convert a skill name to the generated agent module name."""
    normalized_name = re.sub(r"[^a-z0-9_]+", "_", skill_name.strip().casefold()).strip("_")
    if normalized_name and normalized_name.endswith("_agent"):
        normalized_name = normalized_name[: -len("_agent")].strip("_")
    return normalized_name or None


def load_agent(agent_name: str) -> ModuleType | None:
    """Load a generated agent module by skill or agent name."""
    try:
        normalized_name = agent_name_for_skill(agent_name)
        if normalized_name is None:
            print(f"Error loading agent '{agent_name}': invalid agent name")
            return None

        agent_module = __import__(
            f"agents.generated.{normalized_name}_agent",
            fromlist=["run"],
        )
        return agent_module
    except ImportError as e:
        print(f"Error loading agent '{agent_name}': {e}")
        return None


def run_agent(agent: ModuleType, task: str, skill_content: str) -> str | None:
    """Execute a task with a loaded agent and return the agent output."""
    try:
        result = agent.run(task, skill_content)
        return result
    except Exception as error:
        skill_name = getattr(agent, "SKILL_NAME", "unknown")
        print(f"Error running agent for skill '{skill_name}': {error}")
        return None

