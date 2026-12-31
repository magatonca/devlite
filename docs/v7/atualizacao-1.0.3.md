# DevLite Updater 1.0.3

## Aplicativos DevLite

O catálogo em `maintenance/update/apps.py` define os nomes, pacotes, arquiteturas e repositórios aceitos pelo instalador. A primeira entrada é `devlite-downloader` para amd64, distribuído pelo [GitHub Releases](https://github.com/magatonca/devlite-downloader/releases/tag/v1.0.0). O cadastro de outro aplicativo exige distribuir uma nova versão do catálogo pelo Updater.

A consulta usa dpkg-query e a última release estável. A comparação usa dpkg --compare-versions. O botão de instalação fica bloqueado quando faltam os arquivos de assinatura. Uma versão igual ou superior já instalada dispensa a instalação.

O DevControl verifica a assinatura destacada de SHA256SUMS com gpgv, o hash do DEB e os campos Package, Version e Architecture. A impressão digital oficial é `34127380FADF4A7565561E4BF9729F210F80C94A`. O instalador autorizado via Polkit repete as verificações em área administrativa protegida e exige o mesmo hash. A simulação do APT bloqueia mudanças em outros pacotes. A instalação usa dpkg.

## Recuperação

O DevControl conserva o cache em `/var/lib/devlite-update/releases`. Cada aplicativo usa `/var/lib/devlite-update/apps/<pacote>/releases`. O bloqueio administrativo e o histórico em `history.jsonl` são comuns. Registros antigos continuam legíveis.

Antes de atualizar um aplicativo instalado manualmente, o Updater tenta recuperar uma cópia assinada da versão atual. Se não conseguir validá-la, interrompe a atualização. A opção **Restaurar aplicativo** precisa de uma versão anterior verificada no cache. Para o próprio DevControl, mantenha a cópia verificada da versão instalada no cache original. A restauração de pacotes não desfaz migrações de dados pessoais.

## Homologação

Os 25 testes do Updater passaram. A instalação do Downloader 1.0.0 usou os artefatos oficiais em raiz temporária. O teste de atualização e retorno usou uma versão 1.1.0 sintética. Os privilégios e o cancelamento do Polkit foram simulados. A interface GTK foi verificada em Xvfb.

A execução geral registrou 709 aprovações, 22 falhas e 2 testes ignorados. Na cópia do commit `f549219`, foram 693 aprovações, 23 falhas e 2 testes ignorados. Todos os 22 testes abaixo falharam nas duas execuções. Os ambientes tinham caminhos distintos. Os dois testes ignorados dependiam de material de aquisição oficial.

```sh
PYTHONPATH="$PWD/pipeline" xvfb-run -a python3 -B -m pytest -p no:cacheprovider -q -rfEs tests v5/tests v6/tests v7/tests maintenance/update
```

Para repetir o ciclo com o DEB original, defina DEVLITE_TEST_DOWNLOADER com o caminho para o pacote homologado 1.0.0. Sem essa variável, o teste usa um pacote sintético.

### Falhas preexistentes por grupo

Os testes de continuação e adaptador dependem de arquivos locais do Adminer e de protótipos ausentes. Os testes de candidatos usam caminhos antigos, referências do host ou a ISO Xubuntu ausente. Os testes de ISO pública precisam da mesma imagem. O teste de execução da v5 encontrou modo 0775 no helper e esperava 0755.

1. `tests/test_continuacao_prototypes.py::ContinuacaoTests::test_adminer_vendor_binding`
2. `tests/test_modern_adapter.py::ModernAdapterTests::test_both_real_views_render_same_seven_files`
3. `tests/test_modern_adapter.py::ModernAdapterTests::test_changed_config_hash_rejected`
4. `tests/test_modern_adapter.py::ModernAdapterTests::test_existing_profiles_stop_automatic_render`
5. `tests/test_modern_adapter.py::ModernAdapterTests::test_missing_theme_stops_render`
6. `tests/test_modern_adapter.py::ModernAdapterTests::test_render_keeps_all_panel_plugins`
7. `tests/test_modern_candidate.py::ModernCandidateTests::test_accepted_images_validate_through_host_baseline_v2`
8. `tests/test_modern_candidate.py::ModernCandidateTests::test_checkpoint_contract_accepts_only_v1_to_v2_host_transition`
9. `tests/test_modern_candidate.py::ModernCandidateTests::test_checkpoint_contract_rejects_artifact_plan_and_transition_changes`
10. `tests/test_modern_candidate.py::ModernCandidateTests::test_checkpoint_reference_sets_keep_all_non_host_artifacts_sealed`
11. `tests/test_modern_candidate.py::ModernCandidateTests::test_checkpoint_validation_pins_contract_report_lock_and_clone_hashes`
12. `tests/test_modern_candidate.py::ModernCandidateTests::test_historical_pack_reader_rejects_an_unapproved_contract_digest`
13. `tests/test_modern_candidate.py::ModernCandidateTests::test_host_baseline_v2_accepts_only_the_authorized_status_transition`
14. `tests/test_modern_candidate.py::ModernCandidateTests::test_host_baseline_v3_accepts_only_the_authorized_gtk_xvfb_transition`
15. `tests/test_modern_candidate.py::ModernCandidateTests::test_modern_wallpaper_and_vscode_launcher_are_pinned`
16. `tests/test_modern_candidate.py::ModernCandidateTests::test_preflight_reaches_first_operation_without_touching_images`
17. `tests/test_modern_candidate.py::ModernCandidateTests::test_source_root_is_derived_from_pinned_image_paths`
18. `tests/test_modern_candidate_iso.py::ModernCandidateISOTests::test_v3_contract_revalidates_visual_inputs_before_accepting_the_job`
19. `tests/test_public_iso.py::PublicISOTests::test_changed_configuration_is_not_accepted`
20. `tests/test_public_iso.py::PublicISOTests::test_failed_build_preserves_claim_and_records_error`
21. `tests/test_public_iso.py::PublicISOTests::test_one_candidate_and_no_global_gate_changes`
22. `v5/tests/test_execution.py::ExecutionTests::test_helper_executable_and_legacy_launcher_opens_same_gui`
