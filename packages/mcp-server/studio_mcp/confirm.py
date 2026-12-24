"""Asks the person, not the assistant, before anything is spent or approved.

Clients that support elicitation show the question to the user themselves. The others cannot, so
the assistant has to state that the user agreed. That is weaker, and the only option they leave.
"""

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.resolve import Elicit
from pydantic import BaseModel, Field


class Decision(BaseModel):
    confirm: bool = Field(title="Yes, go ahead")


def ask_user(
    context: Context, question: str, *, user_confirmed: bool
) -> Decision | Elicit[Decision]:
    if _can_ask(context):
        return Elicit(question, Decision)
    if not user_confirmed:
        raise ToolError(
            f"The user has to agree first. Ask them: {question} "
            "Call again with user_confirmed=true only after they said yes."
        )
    return Decision(confirm=True)


def require_yes(decision: Decision) -> None:
    if not decision.confirm:
        raise ToolError("The user said no. Nothing was changed or spent.")


def _can_ask(context: Context) -> bool:
    capabilities = context.client_capabilities
    elicitation = capabilities.elicitation if capabilities else None
    return elicitation is not None and (elicitation.form is not None or elicitation.url is None)
