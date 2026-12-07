FROM mcr.microsoft.com/dotnet/sdk:8.0-alpine
ENV NUGET_PACKAGES=/deps/nuget DOTNET_NOLOGO=1 DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1
WORKDIR /warm
RUN dotnet new console -lang "VB" -n app -o . && dotnet add package Microsoft.Data.Sqlite --version 8.0.11 && dotnet build -o /tmp/warm && rm -rf /tmp/warm && chmod -R a+rwX /deps
