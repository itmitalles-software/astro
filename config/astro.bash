# SPDX-License-Identifier: GPL-3.0-or-later
# Sourced by the managed .bashrc block; never wrap or replace Kitty's shell.
# Reapply the prompt to descendant shells too; only the greeting is once/pane.
# Persistent sessions (astro-session) have no KITTY_WINDOW_ID of their own.
if [[ $- == *i* && ( -n ${KITTY_WINDOW_ID-} || ( -n ${SHPOOL_SESSION_NAME-} && ${TERM-} == xterm-kitty ) ) ]]; then
    _astro_prompt=${KITTY_CONFIG_DIRECTORY:-${XDG_CONFIG_HOME:-$HOME/.config}/kitty}/astro_prompt.bash
    # The configured path is runtime-specific, rather than a static source file.
    # shellcheck disable=SC1090
    [[ ! -r $_astro_prompt ]] || source "$_astro_prompt"
    unset _astro_prompt
    # Capability-enabled tools such as nvtop (cap_perfmon) ignore user TERMINFO
    # in glibc AT_SECURE mode and fail when xterm-kitty is only in Kitty's bundle.
    if [[ ${TERM-} == xterm-kitty ]] && ! declare -F nvtop >/dev/null && ! alias nvtop >/dev/null 2>&1; then
        nvtop() { TERM=xterm-256color command nvtop "$@"; }
    fi
fi
_astro_greet_key=''
if [[ -n ${KITTY_WINDOW_ID-} ]]; then
    _astro_greet_key=$KITTY_WINDOW_ID
elif [[ -n ${SHPOOL_SESSION_NAME-} && ${TERM-} == xterm-kitty ]]; then
    _astro_greet_key=shpool:$SHPOOL_SESSION_NAME
fi
if [[ $- == *i* && -z ${BASH_EXECUTION_STRING-} && -n $_astro_greet_key && ${ASTRO_GREETED_WINDOW-} != "$_astro_greet_key" ]]; then
    # bash -ic command panes must start their agent/monitor without waiting.
    # Descendant shells skip the same greeting; newly created panes/sessions have a new key.
    export ASTRO_GREETED_WINDOW=$_astro_greet_key
    _astro_intro=${KITTY_CONFIG_DIRECTORY:-${XDG_CONFIG_HOME:-$HOME/.config}/kitty}/astro_intro.py
    if [[ -r $_astro_intro ]] && command -v python3 >/dev/null 2>&1; then
        command python3 "$_astro_intro"
    fi
    unset _astro_intro
fi
unset _astro_greet_key
# kitty adds its shell integration (prompt marks, the directory for new panes,
# the title) only to a shell it starts itself. astro-shell starts this shell and
# shpool starts a session's, so load it here. A shell kitty did start is left
# alone: its integration is still loading (kitty_bash_inject) or already there.
# Load this before _astro_session_hook so kitty's prompt command runs first and
# does not trigger _astro_session_preexec before the user's command.
if [[ $- == *i* && -z ${BASH_EXECUTION_STRING-} && ${ASTRO_SHELL_INTEGRATION-} != off && -z ${kitty_bash_inject-} \
      && ( -n ${KITTY_WINDOW_ID-} || ( -n ${SHPOOL_SESSION_NAME-} && ${TERM-} == xterm-kitty ) ) ]] \
      && ! [[ -v '_ksi_prompt[sourced]' ]]; then
    # A session shell has no KITTY_INSTALLATION_DIR; Astro's kitty lives in ~/.local.
    for _astro_kitty in "${KITTY_INSTALLATION_DIR-}" "$HOME/.local/kitty.app/lib/kitty" /usr/lib/kitty; do
        if [[ -n $_astro_kitty && -r $_astro_kitty/shell-integration/bash/kitty.bash ]]; then
            KITTY_SHELL_INTEGRATION=${KITTY_SHELL_INTEGRATION:-enabled}
            # The path depends on where kitty is installed.
            # shellcheck disable=SC1091
            source "$_astro_kitty/shell-integration/bash/kitty.bash"
            break
        fi
    done
    unset _astro_kitty
fi
# In a persistent session the pane's foreground process is shpool or ssh, so
# Astro cannot see the agent CLI; the shell reports it as a kitty user variable.
if [[ $- == *i* && -n ${SHPOOL_SESSION_NAME-} && ${TERM-} == xterm-kitty ]]; then
    _astro_report_agent() {
        printf '\e]1337;SetUserVar=astro_agent%s\a' "${1:+=$(printf %s "$1" | base64 -w0)}"
    }
    _astro_report_host() {
        printf '\e]1337;SetUserVar=astro_host=%s\a' "$(printf %s "$1" | base64 -w0)"
    }
    # Report where an ssh command line leads, unless it needs shell expansion.
    _astro_report_ssh() {
        local _word _skip=0 _seen=0
        for _word in "$@"; do
            if (( ! _seen )); then
                [[ ${_word##*/} != ssh ]] || _seen=1
            elif (( _skip )); then
                _skip=0
            elif [[ $_word =~ ^-[^BbcDEeFIiJLlmOoPpQRSWw-]*([BbcDEeFIiJLlmOoPpQRSWw](.*))?$ ]]; then
                [[ -z ${BASH_REMATCH[1]} || -n ${BASH_REMATCH[2]} ]] || _skip=1
            elif [[ $_word != -- ]]; then
                if [[ $_word =~ ^[][A-Za-z0-9@._:/%-]+$ ]]; then
                    _astro_ssh_reported=1
                    _astro_report_host "$_word"
                fi
                return 0
            fi
        done
    }
    _astro_session_prompt() {
        local _rc=${1:-$?}
        unset _astro_rc
        _astro_report_agent
        printf '\e]1337;SetUserVar=astro_title\a'
        if [[ -n ${_astro_ssh_reported-} ]]; then
            unset _astro_ssh_reported
            _astro_report_host "$HOSTNAME"
        fi
        _astro_at_prompt=1
        return "$_rc"
    }
    # Runs before every simple command; only the first one after a prompt counts.
    _astro_session_preexec() {
        [[ -n ${_astro_at_prompt-} ]] || return 0
        # shellcheck disable=SC2016
        case $BASH_COMMAND in
            _astro_rc=*|_astro_session_prompt*|'if [[ -z ${_astro_trap_checked-} ]]; then'*) return 0 ;;
        esac
        local _astro_pc
        for _astro_pc in "${PROMPT_COMMAND[@]}"; do
            if [[ -n $_astro_pc && ( $_astro_pc == "$BASH_COMMAND" || $_astro_pc == *"; $BASH_COMMAND"* || $_astro_pc == *$'\n'"$BASH_COMMAND"* || $_astro_pc == *"$BASH_COMMAND;"* || $_astro_pc == *"$BASH_COMMAND"$'\n'* ) ]]; then
                return 0
            fi
        done
        _astro_at_prompt=
        local _astro_words _astro_word _astro_skip=0 _astro_expect_val=0
        read -ra _astro_words <<< "$BASH_COMMAND"
        for _astro_word in "${_astro_words[@]}"; do
            if (( _astro_expect_val )); then
                _astro_expect_val=0
                continue
            fi
            if (( _astro_skip == 1 )); then
                case $_astro_word in
                    --) _astro_skip=0; continue ;;
                    -u|-C|-S|--unset|--chdir|--split-string) _astro_expect_val=1; continue ;;
                    -*) continue ;;
                esac
                _astro_skip=0
            elif (( _astro_skip == 2 )); then
                case $_astro_word in
                    -v|-V) break ;;
                    --) _astro_skip=0; continue ;;
                    -*) continue ;;
                esac
                _astro_skip=0
            fi
            case $_astro_word in
                *=*) continue ;;
                env) _astro_skip=1; continue ;;
                command) _astro_skip=2; continue ;;
                builtin|exec|nohup|time) continue ;;
            esac
            case ${_astro_word##*/} in
                claude|codex|hermes|agy) _astro_report_agent "${_astro_word##*/}" ;;
                hermes-hybrid) _astro_report_agent hermes ;;
                ssh) _astro_report_ssh "${_astro_words[@]}" ;;
            esac
            break
        done
    }
    # Sourced files and functions cannot see an existing DEBUG trap, so the first
    # prompt installs it, and only when nothing else owns the trap.
    if [[ -z ${_astro_session_hook_installed-} ]]; then
        _astro_session_hook_installed=1
        # shellcheck disable=SC2016
        _astro_session_hook='_astro_rc=$?; if [[ -z ${_astro_trap_checked-} ]]; then _astro_trap_checked=1; [[ -n $(trap -p DEBUG) ]] || trap _astro_session_preexec DEBUG; fi; _astro_session_prompt "$_astro_rc"'
        if [[ $(declare -p PROMPT_COMMAND 2>/dev/null) == 'declare -a'* ]]; then
            PROMPT_COMMAND+=("$_astro_session_hook")
        else
            # PROMPT_COMMAND is a plain string here; the branch above handles arrays.
            # shellcheck disable=SC2128,SC2178
            PROMPT_COMMAND=${PROMPT_COMMAND:+$PROMPT_COMMAND$'\n'}$_astro_session_hook
        fi
        unset _astro_session_hook
    fi
fi
