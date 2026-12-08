{{- define "platform-stack.name" -}}
platform-stack
{{- end }}

{{- define "platform-stack.labels" -}}
app.kubernetes.io/name: {{ include "platform-stack.name" . }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version | replace "+" "_" }}
{{- end }}
