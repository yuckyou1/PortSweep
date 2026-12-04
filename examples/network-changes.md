# Compare local network state

These examples use the `develop/v0.2.0` source installation. Ports and names in example output are synthetic.

## Start and stop a development stack

```console
portsweep snapshot save before-dev
```

Start your stack, then compare against the baseline and capture the running state.

```console
portsweep diff before-dev
portsweep snapshot save running-dev
```

After stopping the stack independently, compare against `running-dev`. Use `scan` or `inspect` for a current view of bindings that remain. Compare the original saved states offline when you need to review the earlier startup.

```console
portsweep diff running-dev --compact
portsweep diff before-dev running-dev --json
portsweep scan --group process
```

## Review an installation or configuration change

Save `before-install`, perform the change independently, then run `portsweep diff before-install`. Newly observed listeners help focus investigation. The comparison alone cannot establish which action caused them.

A disposable service that changes its bind from `127.0.0.1:3000` to `0.0.0.0:3000` can produce a row like this when the captures support correlation:

```text
3000/tcp  Binding scope changed / newly observed wildcard
  127.0.0.1:3000 -> 0.0.0.0:3000
```

When multiple bindings are plausible or collection is broadly limited, the diff reports observations separately. A wildcard binding can broaden local acceptance. Actual reachability depends on firewall, routing, and socket behavior.

## Read automation results

```sh
portsweep diff before-dev running-dev --json > changes.json
status=$?
case "$status" in
  0) echo 'Comparison complete' ;;
  5) echo 'Review coverage and observations in changes.json' ;;
  *) exit "$status" ;;
esac
```

Status `5` still produces a JSON comparison. Check `coverage`, `limitations`, and each change's `evidence`. `not_observed_in_target` describes this comparison window. It cannot establish that an application stopped or a port can be reserved.

[Command reference](../docs/cli.md#network-state-comparison) · [Storage and retention](../docs/storage.md)
