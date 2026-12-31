# Validação do DevLite Updater 1.0.4

Em 31/12/2026, o pacote original `devlite-update_1.0.4_amd64.deb` foi conferido sem recompilação.

- SHA-256 `cd5bf8031875be92cfed5c8234bb98f8fa03b283f0c34b86c7b7b1af66727e7d`.
- Assinatura destacada de SHA256SUMS validada pelo gpgv com a chave pública oficial `34127380FADF4A7565561E4BF9729F210F80C94A`.
- Catálogo, interface e instalador idênticos aos fontes. Arquivos do pacote pertencem a root, com instalador e scripts de manutenção em modo 0755 e chaveiro em 0644.
- A simulação do APT atualizou apenas devlite-update de 1.0.3 para 1.0.4.
- Passaram 23 testes de maintenance/update, incluindo GTK sob Xvfb, consulta offline, atualização simulada do Player, dependências, recuperação simulada e rejeição de arquitetura incompatível.
- Na homologação, o Downloader 1.0.1 e o Player 1.0.0 foram instalados em raízes temporárias com dpkg. Os arquivos de teste permaneceram intactos. Cópias com assinatura ou checksum adulterado foram rejeitadas.

## Limites

Os dois testes de SignedPackages e test_package_manifest_signature_and_tamper_detection criam chaves temporárias. O último também exporta material privado de teste e recompila o pacote. Foram excluídos para respeitar as restrições da publicação. A validação com artefatos oficiais não cobre todos os casos dessas simulações, como interrupção durante a descompactação.

A suíte geral da distribuição ficou fora desta validação focada no Updater. Não houve instalação ou rollback no sistema principal para preservar o ambiente. A autorização gráfica e a abertura de aplicativos foram simuladas no teste GTK.
