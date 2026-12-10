#!/usr/bin/env python3
"""
ALICE Web Interface using Gradio
Browser-based UI for interacting with ALICE.

The AI model is loaded once and shared, but every browser tab gets its own
conversation: its own mode, recent context and (once a name is entered)
its own long-term memory.
"""

import argparse
import inspect

import gradio as gr

from alice_core import ALICE

alice = None  # Created in main(), shared by all visitors


def _supports(func, name):
    return name in inspect.signature(func).parameters


def _chatbot_options():
    """Chatbot options for the installed Gradio version (5 or 6)"""
    options = {}
    if _supports(gr.Chatbot.__init__, "type"):
        options["type"] = "messages"  # Gradio 5; Gradio 6 only has this format
    if _supports(gr.Chatbot.__init__, "show_copy_button"):
        options["show_copy_button"] = True  # Gradio 5
    elif _supports(gr.Chatbot.__init__, "buttons"):
        options["buttons"] = ["copy"]  # Gradio 6
    return options


def _message(role, text):
    return {"role": role, "content": text}


def _session(session):
    """This tab's conversation, created on first use as a temporary guest"""
    return session or alice.new_session(can_control_system=False)


def on_load(session):
    session = _session(session)
    return [_message("assistant", alice.greeting(session))], session, session.mode


def respond(message, chat_history, session):
    """Send a message and add the exchange to the chat"""
    session = _session(session)
    if not message or not message.strip():
        return "", chat_history, session, session.mode
    reply = alice.process_input(message, session)
    chat_history = list(chat_history or []) + [
        _message("user", message), _message("assistant", reply)]
    # A typed /mode command changes the mode, so keep the dropdown in step
    return "", chat_history, session, session.mode


def _account_status(session, note=""):
    if session.remember:
        status = f"Logged in as **{session.display_name or session.user_id}**."
    else:
        status = ("You're chatting as a **guest**: nothing is remembered after you leave. "
                  "Log in or create an account so ALICE remembers you.")
    return f"{status}\n\n{note}" if note else status


def _welcome(session, message):
    facts = alice.memory.get_user_facts(session.user_id)
    text = f"{message} {alice.greeting(session)}"
    if facts or session.short_term:
        text += (f"\n\n(I remember {len(facts)} thing{'s' if len(facts) != 1 else ''} "
                 "about you, and our last chat in this mode.)")
    return [_message("assistant", text)]


def _account_action(action):
    """Log in or create an account. On failure the chat and session stay
    as they were and the reason is shown under the login form."""
    def handler(name, password, chat_history, session):
        session = _session(session)
        new_session, message = action(name, password, mode=session.mode)
        if new_session is None:
            return chat_history, session, session.mode, _account_status(session, f"⚠️ {message}"), ""
        return (_welcome(new_session, message), new_session, new_session.mode,
                _account_status(new_session), "")
    return handler


def log_out(session):
    session = _session(session)
    guest = alice.new_session(mode=session.mode, can_control_system=False)
    return ([_message("assistant", "You've logged out. " + alice.greeting(guest))],
            guest, guest.mode, _account_status(guest), "")


def change_password(current, new, session):
    session = _session(session)
    return alice.change_password(session, current, new), "", "", session


def switch_mode(mode, chat_history, session):
    session = _session(session)
    result = alice.switch_mode(mode, session)
    return list(chat_history or []) + [_message("assistant", result)], session


def clear_chat(session):
    """Clear the chat and start fresh context (long-term memory is kept)"""
    session = _session(session)
    session.short_term.clear()
    return [_message("assistant", alice.greeting(session))], session


def run_command(command):
    def handler(session):
        session = _session(session)
        return alice.process_input(command, session), session
    return handler


def build_interface(alice_instance):
    """Create the Gradio app for a started ALICE instance"""
    global alice
    alice = alice_instance
    blocks_options = {"title": "ALICE - Local AI Companion"}
    if _supports(gr.Blocks.__init__, "theme"):
        blocks_options["theme"] = gr.themes.Soft()  # Gradio 5; Gradio 6 sets it in launch()

    with gr.Blocks(**blocks_options) as demo:
        session = gr.State(None)

        gr.Markdown("""
        # ALICE - Artificial Learning Intelligent Conversational Entity
        ### Your Local AI Companion
        """)

        with gr.Row():
            with gr.Column(scale=2):
                chatbot = gr.Chatbot(label="Conversation", height=500, **_chatbot_options())
                msg = gr.Textbox(
                    label="Your message",
                    placeholder="Type your message and press Enter... (or use /help for commands)",
                    lines=1,
                    max_lines=6  # Grows for longer messages; Enter sends
                )
                with gr.Row():
                    send_btn = gr.Button("Send", variant="primary")
                    clear_btn = gr.Button("Clear")

                gr.Markdown("""
                **Commands:** `/help` `/status` `/memory` `/facts` `/remember <thing>: <value>` `/forget <thing>` `/mode <name>`

                **Note:** Response generation takes 5-15 seconds on CPU
                """)

            with gr.Column(scale=1):
                gr.Markdown("## Control Panel")

                with gr.Group():
                    account_status = gr.Markdown(
                        "You're chatting as a **guest**. Log in or create an account "
                        "so ALICE remembers you.")
                    name_box = gr.Textbox(label="Name")
                    password_box = gr.Textbox(label="Password", type="password")
                    with gr.Row():
                        login_btn = gr.Button("Log in", variant="primary")
                        create_btn = gr.Button("Create account")
                    logout_btn = gr.Button("Log out")
                with gr.Accordion("Change password", open=False):
                    current_password = gr.Textbox(label="Current password", type="password")
                    new_password = gr.Textbox(label="New password", type="password")
                    change_btn = gr.Button("Change password")
                    change_result = gr.Markdown()

                gr.Markdown("### Quick Actions")
                mode_dropdown = gr.Dropdown(
                    choices=alice.persona_manager.mode_names(),
                    value=alice.config.current_mode,
                    label="AI Mode"
                )
                mode_btn = gr.Button("Switch Mode")

                status_btn = gr.Button("System Status")
                memory_btn = gr.Button("View Recent Memory")
                facts_btn = gr.Button("What ALICE Remembers")
                info_output = gr.Textbox(label="Info", lines=10)

                gr.Markdown(f"""
                ---
                ### Hardware Info
                Model: `{alice.config.model_name}`

                Expect 5-15 second response times on CPU
                """)

        demo.load(on_load, inputs=[session], outputs=[chatbot, session, mode_dropdown])
        send_btn.click(respond, inputs=[msg, chatbot, session],
                       outputs=[msg, chatbot, session, mode_dropdown])
        msg.submit(respond, inputs=[msg, chatbot, session],
                   outputs=[msg, chatbot, session, mode_dropdown])
        clear_btn.click(clear_chat, inputs=[session], outputs=[chatbot, session])
        login_inputs = [name_box, password_box, chatbot, session]
        login_outputs = [chatbot, session, mode_dropdown, account_status, password_box]
        login = _account_action(alice.login)
        login_btn.click(login, inputs=login_inputs, outputs=login_outputs)
        password_box.submit(login, inputs=login_inputs, outputs=login_outputs)
        create_btn.click(_account_action(alice.create_account),
                         inputs=login_inputs, outputs=login_outputs)
        logout_btn.click(log_out, inputs=[session], outputs=login_outputs)
        change_btn.click(change_password, inputs=[current_password, new_password, session],
                         outputs=[change_result, current_password, new_password, session])
        mode_btn.click(switch_mode, inputs=[mode_dropdown, chatbot, session], outputs=[chatbot, session])
        status_btn.click(run_command("/status"), inputs=[session], outputs=[info_output, session])
        memory_btn.click(run_command("/memory"), inputs=[session], outputs=[info_output, session])
        facts_btn.click(run_command("/facts"), inputs=[session], outputs=[info_output, session])

    return demo


def main(argv=None):
    """Launch the web interface"""
    parser = argparse.ArgumentParser(description="ALICE web interface")
    parser.add_argument("--host", help="Address to listen on (default: web_host in alice_config.yaml)")
    parser.add_argument("--port", type=int, help="Port (default: web_interface_port in alice_config.yaml)")
    parser.add_argument("--no-browser", action="store_true", help="Don't open a browser window")
    args = parser.parse_args(argv)

    alice_instance = ALICE()
    alice_instance.start()
    demo = build_interface(alice_instance)

    config = alice_instance.config
    host = args.host or config.web_host
    port = args.port or config.web_interface_port

    launch_options = {
        "server_name": host,
        "server_port": port,
        "share": False,  # Never create a public link: ALICE stays on your network
        "inbrowser": not args.no_browser,
    }
    if config.web_password:
        launch_options["auth"] = (config.web_username, config.web_password)
    elif host not in ("127.0.0.1", "localhost"):
        print("⚠️  No web_password is set: anyone on your network can open ALICE.")
        print("   Set web_password in alice_config.yaml to require a login.")
    if _supports(gr.Blocks.launch, "theme"):
        launch_options["theme"] = gr.themes.Soft()  # Gradio 6

    print(f"Starting ALICE Web Interface on http://localhost:{port}")
    demo.launch(**launch_options)


if __name__ == "__main__":
    main()
