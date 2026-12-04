# Development port workflows

Use the local `develop/v0.2.0` source install for these commands.

## Node.js and Next.js

Add a preflight script to a project after installing PortSweep in the shell used by npm.

```json
{
  "scripts": {
    "predev": "portsweep check 3000",
    "dev": "next dev"
  }
}
```

`npm run dev` runs `predev` first. A nonzero result stops npm before Next.js starts. On partial views such as Linux, an absent bind can return 3. Decide explicitly whether to warn and continue in a wrapper based on your local workflow.

## Python servers and development stacks

```sh
portsweep check 8000 --address 127.0.0.1 && python -m http.server 8000 --bind 127.0.0.1
portsweep check 3000 5432 6379
```

Choose the port before launching the stack. For a visible conflict on 3000, start with `portsweep free 3000 --dry-run` to see the process and affected bindings. If the process should stay running, try `portsweep free 3000 --suggest --range 3000-3010`. Candidate ports are unreserved.

## Shell or CI with JSON

```sh
code=0
portsweep check 3000 5432 6379 --json > port-check.json || code=$?
python -c 'import json; d=json.load(open("port-check.json")); print([(a["port"], a["status"]) for a in d["assessments"]])'
case "$code" in
  0) printf '%s\n' 'No matching binding observed' ;;
  1) printf '%s\n' 'Observed binding. Review the requested ports.' ;;
  2) printf '%s\n' 'Check the invocation or socket collector.' ;;
  3) printf '%s\n' 'Port visibility is inconclusive.' ;;
esac
exit "$code"
```

Run that example with valid port arguments. Usage errors return 2 and only write diagnostics, so a wrapper accepting arbitrary arguments should check whether JSON was produced before parsing. See the [CLI reference](../docs/cli.md#port-preflight) for coverage behavior and the full schema.
