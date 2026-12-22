# Install BIRCH

BIRCH is a set of four agent skills. Your agent brings the model, the permissions and the local tools. The scripts in the skills need Python 3.11 or later. Start a fresh session after each install.

[Claude Code](#claude-code) · [Codex, Cursor and other agents](#codex-cursor-and-other-agents) · [GitHub CLI](#a-pinned-version-with-the-github-cli) · [ZIP files](#zip-files) · [Source checkout](#source-checkout) · [Home](../README.md)

## Claude Code

```text
/plugin install birch --marketplace Exokern/birch
```

This installs all four skills and needs Claude Code 2.1.275 or later. In an older version, use two commands.

```text
/plugin marketplace add Exokern/birch
/plugin install birch@exokern
```

## Codex, Cursor and other agents

```sh
npx skills add Exokern/birch
```

The command needs Node.js. It asks which of the four skills you want and which agent should get them. To install a single skill, name it.

```sh
npx skills add Exokern/birch --skill robot-check
```

## A pinned version with the GitHub CLI

The commands above install the current files from the `main` branch. This way you get a fixed release instead. Use a current [GitHub CLI](https://cli.github.com/manual/gh_skill_install) from your repository. Choose the command for your agent.

```sh
# Codex
gh skill install Exokern/birch birch-robotics-engineer@v1.10.0 --agent codex --scope project

# Claude Code
gh skill install Exokern/birch birch-robotics-engineer@v1.10.0 --agent claude-code --scope project
```

For another [Agent Skills](https://agentskills.io/) host, use its `--agent` value. To install one of the other skills, replace `birch-robotics-engineer@v1.10.0` with `robot-check@v1.10.0`, `robot-task-verification@v1.10.0` or `robot-policy-deployment@v1.10.0`.

## ZIP files

**New project.** [Download the project ZIP](https://github.com/Exokern/birch/releases/download/v1.10.0/birch-project-1.10.0.zip), unpack it into a new directory and open `birch-project` in Codex or Claude Code. It contains the skill and a short [Codex](https://developers.openai.com/codex/guides/agents-md/) or [Claude Code](https://code.claude.com/docs/en/memory) project instruction to use it for robotics. Keep existing project instructions intact.

**Another agent.** Extract the `birch-robotics-engineer` folder from the [portable ZIP](https://github.com/Exokern/birch/releases/download/v1.10.0/birch-robotics-engineer-skill-1.10.0.zip) into your agent's skill directory.

The [release page](https://github.com/Exokern/birch/releases/tag/v1.10.0) has a ZIP for each skill, the Python packages and checksums.

## Source checkout

The experiments in these docs run from a checkout. You need Git and [uv](https://docs.astral.sh/uv/). The commands use macOS or Linux paths.

```sh
git clone --branch v1.10.0 --depth 1 https://github.com/Exokern/birch.git
cd birch
uv venv --python 3.13 .venv
uv pip install --python .venv ".[simulation]"
. .venv/bin/activate
birch doctor
```

This also installs the optional companion, a command-line program called `birch`. It is needed for recording and for running models. The [setup guide](../skills/birch-robotics-engineer/references/setup.md) lists the other optional packages. Continue with [the first exercise](learning.md#first-exercise-with-no-hardware).

## If you have the older birch skill

Keep your local edits and disable that copy before you start a new session. The companion command is still called `birch`.

## Before the first session

Read [SKILL.md](../skills/birch-robotics-engineer/SKILL.md) to see what your agent will be told. Check which files your AI host may read and send. See [security and data handling](../SECURITY.md).

[Guide](guide.md) · [Evidence and limits](validation.md) · [Home](../README.md)
