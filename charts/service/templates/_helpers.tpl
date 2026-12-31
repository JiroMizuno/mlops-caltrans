{{/* Level 2 · Fluent */}}

{{/*
Full image address: <registry>/<repository>:<tag>. The release name is the service name.
Every part is required, so a missing one stops the sync instead of starting a wrong image.
*/}}
{{- define "service.image" -}}
{{- $registry := required "registry is empty: check the annotation on the in-cluster Secret in argocd" .Values.registry -}}
{{- $image := required (printf "no entry for %s in image-tags.yaml" .Release.Name) (index .Values.images .Release.Name) -}}
{{- printf "%s/%s:%s" $registry (required "repository is missing" $image.repository) (required "tag is missing" $image.tag) -}}
{{- end }}

{{- define "service.labels" -}}
app.kubernetes.io/name: {{ .Release.Name }}
app.kubernetes.io/part-of: traffic-mlops
{{- end }}