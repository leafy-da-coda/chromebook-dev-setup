if [ -f /etc/ai-shared/.ai_sysprompt ]; then
    export CUSTOM_SYSTEM_PROMPT="$(cat /etc/ai-shared/.ai_sysprompt)"
fi
if [ -f /etc/ai-shared/.groq_key ] && [ -z "$GROQ_API_KEY" ]; then
    export GROQ_API_KEY="$(cat /etc/ai-shared/.groq_key)"
fi
if ! id -nG "$USER" 2>/dev/null | grep -qwE "sudo|root"; then
    export LINUX_AI_ADMIN="false"
    readonly LINUX_AI_ADMIN
    readonly CUSTOM_SYSTEM_PROMPT
fi
