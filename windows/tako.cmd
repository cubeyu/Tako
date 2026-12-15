@echo off
rem `tako` in the packaged build. The Mac has it as a script; here it is the same brain under
rem a name clients look for:
rem   tako ask "..." --window Notepad      hand Tako a job and hear how it ended
rem   tako mcp                             an assistant hangs Tako on, MCP over stdin/stdout
rem   tako acp                             an editor hangs Tako on, ACP over stdin/stdout
rem stdout belongs to the protocol; logs and hints go to stderr.
"%~dp0Tako.exe" %*
