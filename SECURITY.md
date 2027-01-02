# Security policy

## Supported versions

| Version | Supported |
| --- | --- |
| 0.1.x | yes |

## What this package does

`ruilvs-mcp` is a thin client. It runs on your machine, validates its arguments locally and forwards
them to the public RUILVS REST API (`RUILVS_API_BASE`, default `https://ruilvs.com`). It stores no
data, keeps no credentials (the API needs no key) and never handles payments.

## Running the streamable HTTP server

- The default bind address is `127.0.0.1`, so only programs on your own machine can reach the server.
- The streamable HTTP transport has **no authentication**. Do not expose it on a public interface
  (`RUILVS_MCP_HOST=0.0.0.0`) without protection: anyone who can reach the port could call the tools
  from your IP address.
- For remote access, run the server behind a reverse proxy that enforces authentication and TLS, and
  keep the server itself bound to loopback.

## Reporting a vulnerability

Please do not open a public issue for a security problem. Report it privately through GitHub
("Security" tab → "Report a vulnerability") if the form is available for this repository, or write
to **info@ruilvs.com**, the support address published on the [About page](https://ruilvs.com/about.html)
of ruilvs.com. Include the version,
a description and the steps to reproduce. You can expect an initial reply within a few business days.
