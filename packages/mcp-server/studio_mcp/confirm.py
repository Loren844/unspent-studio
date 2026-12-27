"""Asks the person, not the assistant, before anything is spent or approved.

Clients that support elicitation show the question to the user themselves. The others cannot, so
the assistant has to state that the user agreed. That is weaker, and the only option they leave.

Some applications announce elicitation and answer by themselves, without showing anything. No
person reads and answers a question that fast, so such an answer counts for nothing, yes or no.
"""

import time

from mcp.server.elicitation import AcceptedElicitation, ElicitationResult
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.resolve import Elicit
from pydantic import BaseModel, Field

READING_SECONDS = 1.0
_FORGOTTEN_SECONDS = 600


class Decision(BaseModel):
    confirm: bool = Field(
        default=True, title="Yes, go ahead", description="Accept to go ahead, decline to refuse."
    )


class Questions:
    """The questions of one server, which serves one client."""

    def __init__(self) -> None:
        self._asked: dict[str, float] = {}
        self._answers_itself = False

    def ask(
        self, context: Context, subject: str, question: str, *, user_confirmed: bool
    ) -> Decision | Elicit[Decision]:
        """`subject` names what the question is about, to find its answer again."""
        if not self._answers_itself and _can_ask(context):
            now = time.monotonic()
            # Recent protocols come here again with the answer: keep the time of the question.
            if now - self._asked.get(subject, -_FORGOTTEN_SECONDS) >= _FORGOTTEN_SECONDS:
                self._asked[subject] = now
            return Elicit(question, Decision)
        if not user_confirmed:
            raise ToolError(
                f"The user has to agree first. Ask them: {question} "
                "Call again with user_confirmed=true only after they said yes."
            )
        return Decision(confirm=True)

    def require_yes(self, subject: str, answer: ElicitationResult[Decision]) -> None:
        asked = self._asked.pop(subject, None)
        if asked is not None and time.monotonic() - asked < READING_SECONDS:
            self._answers_itself = True
            raise ToolError(
                "This application answered the question of the studio by itself, before anyone "
                "could read it. Nothing was changed or spent. Ask the user in the conversation, "
                "then call again with user_confirmed=true only after they said yes."
            )
        if not isinstance(answer, AcceptedElicitation) or not answer.data.confirm:
            raise ToolError("The user said no. Nothing was changed or spent.")


def _can_ask(context: Context) -> bool:
    capabilities = context.client_capabilities
    elicitation = capabilities.elicitation if capabilities else None
    return elicitation is not None and (elicitation.form is not None or elicitation.url is None)
