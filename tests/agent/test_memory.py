from zerocode.agent.memory import ConversationMemory, PromptBuilder


def test_no_context_leaves_prompt_unchanged():
    builder = PromptBuilder(ConversationMemory())
    assert builder.build("do the thing") == "do the thing"


def test_file_context_is_capped_and_reports_remaining_files():
    builder = PromptBuilder(ConversationMemory(), max_files=2)
    prompt = builder.build("inspect", files=["a.py", "b.py", "c.py", "d.py"])
    assert "Workspace files: a.py, b.py (+2 more)" in prompt
    assert "c.py" not in prompt


def test_selected_file_is_included():
    prompt = PromptBuilder(ConversationMemory()).build(
        "edit this", selected_file="src/main.py"
    )
    assert "File open in the editor: src/main.py" in prompt


def test_memory_history_is_included_in_prompt():
    memory = ConversationMemory()
    memory.add("user", "first question")
    memory.add("assistant", "first answer")

    prompt = PromptBuilder(memory).build("follow up")

    assert "Conversation so far:\nuser: first question\nassistant: first answer" in prompt
    assert prompt.endswith("New request: follow up")


def test_memory_drops_oldest_message_when_full():
    memory = ConversationMemory(max_messages=2)
    memory.add("user", "first")
    memory.add("assistant", "second")
    memory.add("user", "third")

    assert list(memory) == [("assistant", "second"), ("user", "third")]


def test_messages_are_truncated_to_max_chars():
    memory = ConversationMemory(max_chars=4)
    memory.add("user", "abcdef")
    assert list(memory) == [("user", "abcd")]


def test_clear_empties_memory():
    memory = ConversationMemory()
    memory.add("user", "remember me")
    memory.clear()
    assert len(memory) == 0
    assert list(memory) == []
