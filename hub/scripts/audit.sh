#!/usr/bin/env bash
# Vulnérabilités connues, licences et liste des composants (SBOM CycloneDX) de ce que l'on installe.
# Refuse toute faille haute ou critique qui a un correctif, sauf justification dans .trivyignore.
# Derrière un proxy d'entreprise : HUB_AUDIT_DOCKER donne des options à « docker run ».
set -uo pipefail
cd "$(dirname "$0")/.."
TRIVY=aquasec/trivy@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36 # 0.77.0
mkdir -p dist
ECHEC=0
uv export --locked --no-dev --no-emit-project -q -o dist/exigences.txt || exit 1
echo "== Python : failles connues"
.venv/bin/pip-audit -r dist/exigences.txt --require-hashes --disable-pip || ECHEC=1
echo "== Python : licences"
.venv/bin/python scripts/licences.py --verifier || ECHEC=1
trivy() {
  # shellcheck disable=SC2086
  docker run --rm -v /var/run/docker.sock:/var/run/docker.sock -v "$PWD/.cache/trivy:/root/.cache/trivy" \
    -v "$PWD/.trivyignore:/ignore:ro" ${HUB_AUDIT_DOCKER:-} "$TRIVY" image -q --scanners vuln "$@"
}
for image in lowsper-hub lowsper-hub-facade; do
  echo "== Image $image"
  trivy --format cyclonedx "$image:local" >"dist/$image.cdx.json" || { ECHEC=1; continue; }
  trivy --severity HIGH,CRITICAL --ignore-unfixed --ignorefile /ignore --exit-code 1 "$image:local" || ECHEC=1
  echo "Sans correctif publié (examinées dans docs/hub/securite.md) :"
  trivy --severity HIGH,CRITICAL --ignore-status fixed --format template \
    --template '{{range .}}{{range .Vulnerabilities}}{{.VulnerabilityID}} {{.Severity}} {{.PkgName}}{{"\n"}}{{end}}{{end}}' \
    "$image:local" | sort -u
done
composants=$(.venv/bin/python -c "import json; print(sum(len(json.load(open(f'dist/lowsper-hub{s}.cdx.json'))['components']) for s in ('', '-facade')))")
[[ $ECHEC == 0 ]] && echo "RÉSUMÉ aucune faille haute corrigible hors justification, $composants composants listés"
exit $ECHEC
