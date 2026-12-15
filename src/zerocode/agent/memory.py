"""Short-term chat memory and the prompt builder."""

from collections import deque


class ConversationMemory:
    """Remember the last few messages. A full deque drops its oldest item."""

    def __init__(self, max_messages: int = 10, max_chars: int = 500) -> None:
        self._messages = deque(maxlen=max_messages)  # oldest on the left
        self._max_chars = max_chars  # cut long messages

    def add(self, role: str, text: str) -> None:
        self._messages.append((role, text[: self._max_chars]))

    def clear(self) -> None:
        self._messages.clear()

    def __len__(self) -> int:
        return len(self._messages)

    def __iter__(self):
        return iter(self._messages)


class PromptBuilder:
    """Turn the user's text plus context and memory into one prompt string."""

    def __init__(self, memory: ConversationMemory, max_files: int = 30) -> None:
        self.memory = memory
        self.max_files = max_files

    def build(self, user_text: str, files=(), selected_file: str | None = None) -> str:
        parts = []
        if files:
            line = "Workspace files: " + ", ".join(files[: self.max_files])
            if len(files) > self.max_files:
                line += f" (+{len(files) - self.max_files} more)"
            parts.append(line)
        if selected_file:
            parts.append(f"File open in the editor: {selected_file}")
        if len(self.memory) > 0:
            history = "\n".join(f"{role}: {text}" for role, text in self.memory)
            parts.append("Conversation so far:\n" + history)
        if not parts:
            return user_text
        parts.append(f"New request: {user_text}")
        return "\n\n".join(parts)
