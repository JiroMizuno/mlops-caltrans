# ADR-014: Code deploys itself through a bot pull request, models need a gate

- Status: Accepted (2027-01-01)
- Deciders: Jiro

## Context
ArgoCD runs what `gitops/` on `main` says (ADR-013). `gitops/serving/image-tags.yaml` names the
build of each service. A tag is the SHA of the merge commit, which doesn't exist before the
merge, so a deploy always needs a second commit. Until now a person made it by hand, after
every code change. The first hand-made deploy also broke `serving.yaml`, and no check noticed.

## Decision
- **Code:** after a merge, `ci.yml` builds only the services whose code differs from what runs.
  A bot then opens a pull request with the new tags. It merges itself when the required checks
  are green.
- **Models:** `model-version.yaml` can't take this route. `pr-checks.yml` fails any bot pull
  request that changes more than `image-tags.yaml`. Until `promote.yml` and its gates exist,
  only a person can change the model.
- The bot is a GitHub App with two permissions, contents and pull requests. It can't change
  workflows, so it can't loosen its own rules. Its key is readable only by jobs on `main`.
- Every pull request renders all services with the files ArgoCD would use. A tag must be a
  commit on `main`.

Why the difference: tests can tell whether code works. They can't tell whether a model is worse
at night. That takes the test set.

Alternatives considered:
- **Committing straight to `main`:** the bot would need an exception from the branch rules, and
  the checks would run after the change is live.
- **`GITHUB_TOKEN` instead of an App:** checks on its pull requests wait for a person's approval.
- **A personal access token:** lives for months and acts as Jiro everywhere it is allowed.
- **ArgoCD Image Updater:** puts Git or ECR credentials in the cluster, which ADR-013 rules out.
- **A moving tag such as `latest`:** Git would no longer say what runs, and undoing is guesswork.

## Consequences
- One merge by a person is enough. Each deploy is one small commit, and undoing one is a revert.
- To undo a bad deploy, revert the bot's pull request first, then the code. Otherwise the next
  merge brings the bad code back.
- Code can change detection quality too, for example the limits in `detector.py`. Only the unit
  tests guard that today. Once the test set exists, such changes should run against it as well.
- The checks prove that a service renders, not that its new pod becomes healthy. Kubernetes
  covers that: the old pod keeps serving until the new one answers its health check.
- A new base image still needs a commit, because nothing rebuilds unchanged code.
