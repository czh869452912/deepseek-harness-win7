"""Verify the current Windows/Python 3.8 candidate, including real browser lanes.

Node and Chromium are development observers, not Portable dependencies.
Dirty previews are explicitly non-publishable; Win7 certification is separate.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.mcp_stdio_oracle import validate_runtime_report as validate_mcp_runtime
from scripts.mcp_http_oracle import validate_runtime_report as validate_mcp_http_runtime
from scripts.acp_mcp_oracle import validate_process as validate_acp_mcp_process
from scripts.subagent_acp_oracle import validate_process as validate_subagent_acp_process
from scripts.subagent_acp_teardown_oracle import validate_runtime as validate_subagent_acp_teardown
from scripts.mcp_disposal_oracle import validate_runtime as validate_mcp_disposal
from scripts.subprocess_ownership_oracle import validate_runtime as validate_subprocess_ownership
from scripts.subprocess_tree_oracle import validate_observations as validate_subprocess_tree
from scripts.projection_cache_failure_oracle import validate_runtime as validate_projection_cache_reads
from scripts.session_observation_read_oracle import validate_runtime as validate_session_observation_reads
from scripts.session_corpus_list_oracle import validate_runtime as validate_session_corpus_list
from scripts.session_corpus_read_oracle import validate_runtime as validate_session_corpus_read
from scripts.session_lineage_oracle import validate_runtime as validate_session_lineage
from scripts.session_event_trace_oracle import validate_runtime as validate_session_event_trace
from scripts.session_filters_oracle import validate_runtime as validate_session_filters
from scripts.session_requests_oracle import validate_runtime as validate_session_requests
from scripts.webserver_reset_probe import validate as validate_webserver_reset
from scripts.python_directory_probe import validate as validate_python_directory
from scripts.session_snapshots_oracle import validate_runtime as validate_session_snapshots
from scripts.query_schema_oracle import validate_runtime as validate_query_schema
from scripts.query_engine_oracle import validate_runtime as validate_query_engine
from scripts.query_unicode_oracle import validate_runtime as validate_query_unicode, source_identity as unicode_source_identity
from scripts.session_text_oracle import validate_runtime as validate_session_text, source_identity as text_source_identity
from scripts.session_tools_oracle import validate_runtime as validate_session_tools, source_identity as tools_source_identity, module_hashes as tools_module_hashes
from scripts.sqlite_format_oracle import validate_runtime as validate_sqlite_format, source_identity as format_source_identity, module_hashes as format_module_hashes, asset_hashes as format_asset_hashes
from scripts.sqlite_provider_oracle import hashes as provider_hashes
from scripts.legacy_session_reader_oracle import validate_runtime as validate_legacy_reader, hashes as legacy_reader_hashes
from scripts.rc1_capabilities_oracle import validate_runtime as validate_rc1_capabilities, digest as rc1_digest
from scripts.jsonl_provider_oracle import validate_runtime as validate_jsonl_provider, source_identity as jsonl_source_identity, MODULES as JSONL_MODULES, ASSETS as JSONL_ASSETS
from scripts.tool_scheduler_oracle import validate_runtime as validate_tool_scheduler, identity as scheduler_identity
from scripts.http_redirect_oracle import NAMES as REDIRECT_NAMES, validate_runtime as validate_http_redirect, identity as redirect_identity
from scripts.javascript_workflow_oracle import validate_runtime as validate_javascript_workflow, identity as javascript_identity
from scripts.runtime_context_oracle import validate_runtime as validate_runtime_context, identity as runtime_context_identity
from scripts.javascript_ready_oracle import validate_runtime as validate_javascript_ready, identity as ready_identity
from scripts.javascript_initial_oracle import validate_runtime as validate_javascript_initial, identity as initial_identity, NAMES as INITIAL_NAMES
from scripts.javascript_errors_oracle import validate_runtime as validate_javascript_errors, identity as errors_identity, NAMES as ERROR_NAMES
from scripts.javascript_errors_cases import VALUE_DAMAGES as JS_ERROR_DAMAGES, SOURCE_DAMAGES as JS_ERROR_SOURCE_DAMAGES
from scripts.session_number_oracle import validate_runtime as validate_session_number, identity as number_identity, NAMES as NUMBER_NAMES
from scripts.session_diagnostic_oracle import validate_runtime as validate_session_diagnostic, identity as diagnostic_identity, NAMES as DIAGNOSTIC_NAMES
from scripts.session_restore_sign_oracle import validate_runtime as validate_session_restore_sign, identity as restore_sign_identity, NAMES as RESTORE_SIGN_NAMES
from scripts.runtime_full_request_oracle import validate_runtime as validate_runtime_full_request, identity as full_request_identity, NAMES as FULL_REQUEST_NAMES
from scripts.deepseek_error_oracle import validate_runtime as validate_deepseek_error, identity as deepseek_error_identity, NAMES as DEEPSEEK_ERROR_NAMES
from scripts.deepseek_capture_oracle import validate_runtime as validate_deepseek_capture, identity as deepseek_capture_identity, NAMES as DEEPSEEK_CAPTURE_NAMES
from scripts.persistence_read_oracle import validate_runtime as validate_persistence_read, identity as read_identity, NAMES as READ_NAMES
from scripts.jsonl_sharing_oracle import validate_runtime as validate_jsonl_sharing, identity as sharing_identity, NAMES as SHARING_NAMES
from scripts.canonical_llm_oracle import validate_runtime as validate_canonical_llm, identity as canonical_llm_identity, NAMES as CANONICAL_LLM_NAMES
from scripts.llm_config_oracle import validate_runtime as validate_llm_config, identity as llm_config_identity, NAMES as LLM_CONFIG_NAMES
from scripts.win32_stat_oracle import validate_runtime as validate_win32_stat, identity as win32_stat_identity, NAMES as WIN32_STAT_NAMES
from scripts.sdk_profile_oracle import validate_runtime as validate_sdk_profile, identity as sdk_profile_identity
from scripts.sdk_profile_values import SCENARIOS as SDK_PROFILE_SCENARIOS
from scripts.sdk_profile_cases import VALUE_DAMAGES as SDK_PROFILE_DAMAGES, SOURCE_DAMAGES as SDK_SOURCE_DAMAGES, EXTRACTED_DAMAGES as SDK_EXTRACTED_DAMAGES
from scripts.permission_presets_oracle import validate_runtime as validate_permission_presets, identity as permission_presets_identity, source_digest as permission_presets_source_digest
from scripts.permission_presets_values import ALL_NAMES as PERMISSION_PRESET_NAMES
from scripts.permission_presets_cases import VALUE_DAMAGES as PERMISSION_PRESET_DAMAGES, SOURCE_DAMAGES as PERMISSION_SOURCE_DAMAGES
from scripts.tool_errors_oracle import validate_runtime as validate_tool_errors, identity as tool_errors_identity
from scripts.tool_errors_oracle import complete_digest as tool_errors_digest, NAMES as TOOL_ERROR_NAMES
from scripts.tool_errors_cases import VALUE_DAMAGES as TOOL_ERROR_DAMAGES, SOURCE_DAMAGES as TOOL_ERROR_SOURCE_DAMAGES
from scripts.tool_durable_oracle import validate_runtime as validate_tool_durable, identity as tool_durable_identity
from scripts.agent_dependencies_oracle import validate_runtime as validate_agent_dependencies, identity as agent_dependencies_identity
from scripts.ask_user_oracle import validate_runtime as validate_ask_user, identity as ask_user_identity
from scripts.subagent_model_oracle import validate_runtime as validate_subagent_model, identity as subagent_model_identity
from scripts.unicode_carrier_oracle import validate_runtime as validate_unicode_carrier, identity as unicode_carrier_identity
from scripts.fs_values_oracle import validate_runtime as validate_fs_values, identity as fs_values_identity
from scripts.message_values_oracle import validate_runtime as validate_message_values, identity as message_values_identity
from scripts.tool_durable_oracle import complete_digest as tool_durable_digest, NAMES as TOOL_DURABLE_NAMES
from scripts.agent_dependencies_oracle import complete_digest as agent_dependencies_digest, NAMES as AGENT_DEPENDENCIES_NAMES
from scripts.ask_user_oracle import complete_digest as ask_user_digest, NAMES as ASK_USER_NAMES
from scripts.subagent_model_oracle import complete_digest as subagent_model_digest, NAMES as SUBAGENT_MODEL_NAMES
from scripts.unicode_carrier_oracle import complete_digest as unicode_carrier_digest, NAMES as UNICODE_CARRIER_NAMES
from scripts.fs_values_oracle import complete_digest as fs_values_digest, GROUPS as FS_VALUES_GROUPS
from scripts.message_values_oracle import complete_digest as message_values_digest, NAMES as MESSAGE_VALUES_NAMES
from scripts.tool_durable_cases import VALUE_DAMAGES as TOOL_DURABLE_DAMAGES, SOURCE_DAMAGES as TOOL_DURABLE_SOURCE_DAMAGES
from scripts.agent_dependencies_cases import VALUE_DAMAGES as AGENT_DEPENDENCIES_DAMAGES, SOURCE_DAMAGES as AGENT_DEPENDENCIES_SOURCE_DAMAGES
from scripts.ask_user_cases import VALUE_DAMAGES as ASK_USER_DAMAGES, SOURCE_DAMAGES as ASK_USER_SOURCE_DAMAGES
from scripts.subagent_model_cases import VALUE_DAMAGES as SUBAGENT_MODEL_DAMAGES, SOURCE_DAMAGES as SUBAGENT_MODEL_SOURCE_DAMAGES
from scripts.unicode_carrier_cases import VALUE_DAMAGES as UNICODE_CARRIER_DAMAGES, SOURCE_DAMAGES as UNICODE_CARRIER_SOURCE_DAMAGES
from scripts.fs_values_cases import VALUE_DAMAGES as FS_VALUES_DAMAGES, SOURCE_DAMAGES as FS_VALUES_SOURCE_DAMAGES
from scripts.message_values_cases import VALUE_DAMAGES as MESSAGE_VALUES_DAMAGES, SOURCE_DAMAGES as MESSAGE_VALUES_SOURCE_DAMAGES
from scripts.exported_host_lifecycle_oracle import observe_native as observe_host_lifecycle, validate_runtime as validate_host_lifecycle, observation_digest as host_lifecycle_digest
PERMISSION_EXTRACTED_DAMAGES = PERMISSION_PRESET_DAMAGES + tuple('source-' + name for name in PERMISSION_SOURCE_DAMAGES) + ('missing', 'source-missing', 'source-hash', 'source-stamp')
from scripts.llm_prepared_oracle import validate_runtime as validate_llm_prepared, identity as llm_prepared_identity, NAMES as LLM_PREPARED_NAMES
from scripts.llm_metadata_oracle import validate_runtime as validate_llm_metadata, identity as llm_metadata_identity, NAMES as LLM_METADATA_NAMES
from scripts.process_artifact_retention import prune_previous_regressions, prune_finished_focus_runs, expire_finished_manifests, prune_completed_regression
from scripts.process_artifact_retention import prune_preflight_copies, prune_previous_preflight_copies
NODE_VERSION = 'v22.22.2'
from scripts.build_portable import DISTRIBUTION_VERSION as PORTABLE_VERSION
PORTABLE_ARCHIVE = 'dist/dsh-win7-portable-v' + PORTABLE_VERSION + '.zip'
PAIRED_DRIVERS = (
    'agent_factory', 'agent_config', 'session_recovery', 'session_live',
    'session_prepared', 'session_storage', 'session_projection', 'deepseek',
    'pi', 'storage_cache', 'workflow_ralph', 'repeat_tool', 'token_meter',
    'pruner', 'compaction', 'maintenance', 'timeout_policy', 'abort',
    'approval', 'inspect', 'cordis_guard', 'cordis_runner',
    'cordis_retirement', 'cordis_tools', 'acp_sessions', 'acp_model_output', 'acp_stdio', 'acp_permissions', 'mcp_stdio', 'mcp_http', 'acp_mcp', 'subagent_acp', 'subagent_acp_teardown', 'mcp_disposal', 'subprocess_ownership', 'subprocess_tree', 'projection_cache_failure', 'session_observation_read', 'session_corpus_list', 'session_corpus_read', 'session_lineage', 'session_event_trace', 'session_filters', 'session_requests', 'session_snapshots', 'query_schema', 'query_engine', 'query_unicode', 'session_text',
)
PAIRED_DRIVERS = PAIRED_DRIVERS + ('session_tools', 'sqlite_format', 'jsonl_provider', 'tool_scheduler', 'http_redirect', 'javascript_workflow', 'runtime_context', 'javascript_ready', 'persistence_read')
PAIRED_DRIVERS = PAIRED_DRIVERS + ('javascript_initial', 'session_number', 'session_diagnostic', 'session_restore_sign')
PAIRED_DRIVERS = PAIRED_DRIVERS + ('runtime_full_request', 'deepseek_error', 'deepseek_capture', 'jsonl_sharing', 'canonical_llm', 'llm_metadata', 'llm_prepared', 'llm_config')
PAIRED_DRIVERS = PAIRED_DRIVERS + ('win32_stat',)
PAIRED_DRIVERS = PAIRED_DRIVERS + ('sdk_profile',)
PAIRED_DRIVERS = PAIRED_DRIVERS + ('javascript_errors',)
PAIRED_DRIVERS = PAIRED_DRIVERS + ('permission_presets',)
PAIRED_DRIVERS = PAIRED_DRIVERS + ('tool_errors',)
PAIRED_DRIVERS = PAIRED_DRIVERS + ('tool_durable',)
PAIRED_DRIVERS = PAIRED_DRIVERS + ('agent_dependencies',)
PAIRED_DRIVERS = PAIRED_DRIVERS + ('ask_user',)
PAIRED_DRIVERS = PAIRED_DRIVERS + ('subagent_model',)
PAIRED_DRIVERS = PAIRED_DRIVERS + ('unicode_carrier',)
PAIRED_DRIVERS = PAIRED_DRIVERS + ('fs_values',)
PAIRED_DRIVERS = PAIRED_DRIVERS + ('message_values',)
OFFICIAL_CONFIGS = ('consumers', 'agent-lifecycle', 'session-recovery', 'session-projection', 'acp', 'acp-app', 'mcp', 'subagent-acp', 'storage-cache', 'session-observation', 'session-corpus', 'session-sqlite-query', 'query-engine-source', 'session-tools-source', 'jsonl-provider-source', 'tool-scheduler-source', 'deepseek-source', 'llm-public-source')
OFFICIAL_CONFIGS += ('web-search-deepseek-source',)
OFFICIAL_CONFIGS += ('plan-source', 'rc1-subagent')
REQUIRED_REGRESSION = {
    'test_office_runtime_packaging': {
        'test_versioned_runtime_identities_match_approved_manifests',
        'test_extracted_gate_checks_actual_office_members_and_provenance',
        'test_release_cli_passes_explicit_office_root',
    },
    'test_ucrt_inputs': {
        'test_actual_sdk_files_keep_exact_identity_and_app_local_layout',
        *{'test_bad_ucrt_input_cannot_replace_previous_release[' + damage + ']'
          for damage in ('missing-binary', 'binary', 'manifest', 'license', 'redist', 'hardlink')},
        *{'test_extracted_ucrt_damage_is_rejected[' + damage + ']'
          for damage in ('missing', 'binary', 'relocated', 'manifest', 'license', 'redist', 'hardlink')},
        *{'test_current_release_requires_complete_ucrt_receipt[' + damage + ']'
          for damage in ('missing-proof', 'missing-provenance', 'wrong-version', 'missing-file', 'changed-hash')},
    },
    'test_ripgrep_compatibility': {
        'test_isolated_native_runtime_runs_in_explicit_workspace',
        'test_native_input_keeps_official_identity_and_licenses',
        'test_fresh_search_process_runs_without_host_ripgrep_or_node',
        *{'test_invalid_native_input_cannot_replace_previous_distribution[' + damage + ']'
          for damage in ('binary', 'license', 'missing-license', 'manifest', 'override', 'hardlink')},
        *{'test_real_search_values_match_pinned_source_native_input[' + str(case) + ']'
          for case in range(9)},
        *{'test_isolated_native_runtime_rejects_incomplete_receipt[' + damage + ']'
          for damage in ('missing', 'root', 'workspace', 'python', 'executable', 'binary', 'binary-sha', 'path',
            'override', 'node', 'version', 'version-exit', 'version-stderr', 'module', 'module-bytes',
            'glob', 'grep', 'meta', 'order', 'flag-type', 'public-extra')},
    },
    'test_plan_mode_contract': {
        *{'test_pending_selection_commits_only_at_accepted_live_step[' + kind + ']'
          for kind in ('reject', 'abort', 'accepted')},
        'test_failed_plan_append_preserves_intent_and_retries_without_blocking_step',
        'test_cancelled_entry_keeps_logged_state_and_no_notice',
        *{'test_review_accepts_only_one_exact_approval[answer' + str(index) + ']'
          for index in range(7)},
        *{'test_review_dismissal_and_abort_keep_plan_state_and_first_outcome[' + code + ']'
          for code in ('ASK_CANCELLED', 'ASK_ABORTED')},
        'test_missing_review_channel_cannot_approve',
        'test_disposed_service_cannot_approve_a_deferred_review',
        'test_approval_is_typed_silent_pending_exit_until_next_step',
        'test_late_command_and_projection_mount_replay_and_dispose',
        *{'test_plan_checkpoint_rejects_invalid_v2_state[' + damage + ']'
          for damage in ('missing-wanted', 'extra-state', 'extra-running', 'invalid-wanted')},
    },
    'test_web_settings_inventory': {
        'test_source_settings_schema_facts_survive_canonical_web_boot[' + case + ']'
        for case in ('deepseek-base', 'retry-union', 'ordinary-provider', 'locale-pattern')
    },
    'test_boot_remote_composition': {
        *{'test_historical_default_model_has_serializable_live_settings[' + value + ']' for value in ('False', 'True')},
        *{'test_boot_commands_remote_serializes_and_owns_effects[' + value + ']' for value in ('False', 'True')},
        *{'test_model_catalog_preserves_error_message_without_code_prefix[' + value + ']' for value in ('error0', 'error1')},
    },
    'test_web_search_deepseek': {
        'test_actual_messages_body_headers_recording_and_web_cap',
        *{'test_search_redirect_rejected_before_location_contact[' + str(code) + ']' for code in (301,302,303,307,308)},
        *{'test_abort_mid_body_closes_owned_socket_and_preserves_reason[' + path + ']' for path in ('/slow', '/error/slow')},
        'test_credentials_snapshot_abort_and_late_rejection_observed',
        'test_historical_settings_live_redaction_detach_and_missing_credentials',
        'test_actual_pinned_source_complete_mapping_availability_and_missing_key',
    },
    'test_app_source_contract': {'test_source_document_projects_into_the_built_document'},
    'test_web_package_contract': {'test_built_index_is_relative_and_declares_the_document_root'},
    'test_settings.TestRegistration': {'test_describes_registered_namespaces_with_schema_json_value_and_applies'},
    'test_cordis_1to1_advanced_parity': {'test_schemastery_to_json_refs_table'},
    'test_schema_parity': {'test_tojson_envelope_shape', 'test_tojson_envelope_roundtrip'},
    'test_frontend_import': {
        'test_actual_pinned_official_frontend_has_complete_build_provenance',
        *{'test_complete_frontend_record_refuses_changed_or_incomplete_inputs[' + damage + ']'
          for damage in ('missing-client', 'changed-client', 'extra-client', 'changed-shell',
            'missing-shell', 'extra-shell', 'duplicate-row', 'wrong-count', 'wrong-digest', 'wrong-pin',
            'wrong-profile', 'wrong-title', 'missing-version', 'extra-record-field')},
    },
    'test_settings_remote': {'test_formal_web_settings_over_authenticated_http'},
    'test_release_preflight': {
        'test_real_frontend_and_runtime_lock_are_resolvable',
        *{'test_invalid_input_fails_before_release_replacement[' + damage + ']'
          for damage in ('missing-client', 'changed-client', 'extra-client', 'wrong-build-profile')},
    },
    'test_subagent_model_consumers': {
        *{'test_historical_source_native_subagent_model_values[' + name + ']' for name in SUBAGENT_MODEL_NAMES},
        *{'test_subagent_model_requires_complete_public_results_and_runtime[' + damage + ']' for damage in SUBAGENT_MODEL_DAMAGES},
        *{'test_subagent_model_source_requires_pinned_guarded_inputs[' + damage + ']' for damage in SUBAGENT_MODEL_SOURCE_DAMAGES},
        'test_subagent_model_owned_interpreter_and_independent_imports',
        'test_portable_subagent_model_refuses_partial_receipts[source]',
        'test_portable_subagent_model_refuses_partial_receipts[native]',
    },
    'test_unicode_carrier_consumers': {
        *{'test_historical_source_native_unicode_carrier_values[' + name + ']' for name in UNICODE_CARRIER_NAMES},
        *{'test_unicode_carrier_requires_complete_public_results_and_runtime[' + damage + ']' for damage in UNICODE_CARRIER_DAMAGES},
        *{'test_unicode_carrier_source_requires_pinned_guarded_inputs[' + damage + ']' for damage in UNICODE_CARRIER_SOURCE_DAMAGES},
        'test_unicode_carrier_owned_interpreter_and_independent_imports',
        'test_portable_unicode_carrier_refuses_partial_receipts[source]',
        'test_portable_unicode_carrier_refuses_partial_receipts[native]',
    },
    'test_canonical_subagent_tools': {
        'test_setup_owns_delegation_tools_before_agent_publication[False]',
        'test_setup_owns_delegation_tools_before_agent_publication[True]',
    },
    'test_fs_values_consumers': {
        *{'test_retained_parser_model_complete_fs_values[' + group + ']' for group in FS_VALUES_GROUPS},
        *{'test_fs_values_refuses_partial_changed_or_foreign_runtime[' + damage + ']' for damage in FS_VALUES_DAMAGES},
        *{'test_fs_values_refuses_changed_source_inputs_or_public_values[' + damage + ']' for damage in FS_VALUES_SOURCE_DAMAGES},
        'test_fs_values_owned_interpreter_requires_independently_approved_imports',
        'test_fs_values_number_equivalence_preserves_booleans_fractions_and_surrogates',
        'test_portable_fs_values_refuses_partial_receipts[source]',
        'test_portable_fs_values_refuses_partial_receipts[native]',
    },
    'test_tool_fs_observation_integration': {
        'test_read_returns_canonical_numbered_content_and_end_marker',
        'test_read_pagination_exposes_the_exact_continuation',
        'test_binary_read_refuses_without_authorizing_a_following_edit',
        'test_read_stats_once_and_guarded_mutations_use_the_observed_basis[False]',
        'test_read_stats_once_and_guarded_mutations_use_the_observed_basis[True]',
    },
    'test_import_paths': {
        *{'test_import_paths_preserves_original_physical_resolution[' + state + '-' + str(check_files) + ']'
          for state in ('missing', 'existing', 'junction', 'dangling-junction') for check_files in (True, False)},
        *{'test_import_paths_live_prefix_never_uses_missing_tree_shortcut[' + str(check_files) + ']'
          for check_files in (True, False)},
        *{'test_grouped_import_validation_retains_missing_file_and_link_refusals[' + state + '-' + str(check_files) + '-' + validator + ']'
          for state in ('missing', 'existing', 'junction', 'dangling-junction')
          for check_files in (True, False) for validator in ('canonical', 'prepared', 'metadata', 'config', 'javascript')},
        *{'test_grouped_import_validation_reads_current_bytes_on_every_call[' + validator + ']'
          for validator in ('canonical', 'prepared', 'metadata', 'config', 'javascript')},
    },
    'test_tools_upstream_parity': {'test_agent_loop_waits_for_owned_tools_and_retires_on_loss'},
    'test_tool_errors_consumers': {
        *{'test_historical_source_native_tool_errors_and_prompt_ownership[' + name + ']' for name in TOOL_ERROR_NAMES},
        *{'test_tool_errors_requires_complete_public_results_and_runtime[' + damage + ']' for damage in TOOL_ERROR_DAMAGES},
        *{'test_tool_errors_source_requires_pinned_guarded_inputs[' + damage + ']' for damage in TOOL_ERROR_SOURCE_DAMAGES},
        'test_tool_errors_owned_interpreter_and_independent_imports',
        'test_portable_tool_errors_refuses_partial_receipts[source]',
        'test_portable_tool_errors_refuses_partial_receipts[native]',
    },
    'test_tool_durable_consumers': {
        *{'test_historical_source_native_durable_tool_results[' + name + ']' for name in TOOL_DURABLE_NAMES},
        *{'test_durable_tools_requires_complete_values_and_runtime[' + damage + ']' for damage in TOOL_DURABLE_DAMAGES},
        *{'test_durable_tools_source_requires_pinned_guarded_inputs[' + damage + ']' for damage in TOOL_DURABLE_SOURCE_DAMAGES},
        'test_durable_tools_owned_interpreter_and_independent_imports',
        'test_portable_durable_tools_refuses_partial_receipts[source]',
        'test_portable_durable_tools_refuses_partial_receipts[native]',
    },
    'test_agent_dependencies_consumers': {
        *{'test_historical_source_native_agent_dependency_lifecycle[' + name + ']' for name in AGENT_DEPENDENCIES_NAMES},
        *{'test_agent_dependencies_requires_complete_values_and_runtime[' + damage + ']' for damage in AGENT_DEPENDENCIES_DAMAGES},
        *{'test_agent_dependencies_source_requires_pinned_guarded_inputs[' + damage + ']' for damage in AGENT_DEPENDENCIES_SOURCE_DAMAGES},
        'test_agent_dependencies_owned_interpreter_and_independent_imports',
        'test_portable_agent_dependencies_refuses_partial_receipts[source]',
        'test_portable_agent_dependencies_refuses_partial_receipts[native]',
    },
    'test_ask_user_consumers': {
        *{'test_historical_source_native_ask_user_protocol[' + name + ']' for name in ASK_USER_NAMES},
        *{'test_ask_user_requires_complete_values_and_runtime[' + damage + ']' for damage in ASK_USER_DAMAGES},
        *{'test_ask_user_source_requires_pinned_guarded_inputs[' + damage + ']' for damage in ASK_USER_SOURCE_DAMAGES},
        'test_ask_user_owned_interpreter_and_independent_imports',
        'test_portable_ask_user_refuses_partial_receipts[source]',
        'test_portable_ask_user_refuses_partial_receipts[native]',
    },
    'test_message_values_consumers': {
        *{'test_historical_source_native_message_values[' + name + ']' for name in MESSAGE_VALUES_NAMES},
        *{'test_message_values_requires_complete_values_and_runtime[' + damage + ']' for damage in MESSAGE_VALUES_DAMAGES},
        *{'test_message_values_source_requires_pinned_guarded_inputs[' + damage + ']' for damage in MESSAGE_VALUES_SOURCE_DAMAGES},
        'test_message_values_owned_interpreter_and_independent_imports',
        'test_portable_message_values_refuses_partial_receipts[source]',
        'test_portable_message_values_refuses_partial_receipts[native]',
    },
    'test_e2e_core_agent_loop_llm_system_prompt_1to1': {
        'test_canonical_assistant_allocation_survives_publication_and_next_request[False]',
        'test_canonical_assistant_allocation_survives_publication_and_next_request[True]',
    },
    'test_message_snapshot_graph': {
        *{'test_detached_message_keeps_aliases_and_dictionary_and_list_cycles[' + name + ']' for name in ('False', 'True')},
        *{'test_identified_message_rejects_nested_mutation[' + name + ']' for name in ('root-set', 'root-delete', 'root-update', 'root-pop', 'source-set', 'content-set', 'content-append', 'content-clear', 'block-update')},
    },
    'test_exported_host_metadata': {
        *{'test_exported_host_metadata_never_evaluates_authored_globals[' + case + ']' for case in ('literal-list', 'literal-tuple', 'empty', 'empty-name', 'nonstring', 'dynamic', 'trailing-body')},
        'test_exported_host_metadata_preserves_all_mount_and_epoch_boundaries',
        'test_client_only_export_does_not_gain_host_dependencies',
    },
    'test_python_plugin_export': {
        'test_python_export_is_explicit_agent_owned_extension',
        'test_canonical_boot_warns_pending_optional_export_without_evaluating_globals',
        'test_canonical_export_dependency_epochs_preserve_owned_globals_and_handlers',
        'test_missing_dependency_is_pending_without_false_publication',
        'test_exported_sdk_dependency_loss_revokes_handlers_and_tools',
        'test_failed_exported_plugin_reverses_partial_registrations',
    },
    'test_cordis_tool_contracts': {'test_manager_registers_exact_source_tool_roster'},
    'test_fs_local_upstream_parity': {
        'test_windows_replacement_errors_preserve_source_metadata_without_retry[%s-%s]' % (code, expected)
        for code, expected in ((1, 'EIO'), (2, 'ENOENT'), (3, 'ENOENT'), (5, 'EACCES'), (20, 'EIO'), (32, 'EIO'), (1175, 'EIO'), (1176, 'EIO'), (1177, 'EIO'))
    },
    'test_process_artifact_retention': {
        *{'test_finished_test_folder_prunes_only_its_own_synthetic_outputs[' + name + ']' for name in ('receipt.json', 'extracted.json')},
        *{'test_finished_test_folder_preserves_unowned_or_real_outputs[' + damage + ']' for damage in ('external', 'nested', 'wrong-owner', 'real-zip', 'unknown-runtime')},
        *{'test_actual_gate_teardown_prunes_finished_test_before_next_test[' + outcome + '-' + placement + ']' for outcome in ('passed', 'failed') for placement in ('owned', 'external')},
        'test_interrupted_cleanup_resumes_without_rewriting_previous_audit[planned]',
        'test_interrupted_cleanup_resumes_without_rewriting_previous_audit[failed]',
        'test_synthetic_content_is_parsed_once_but_rechecked_before_deletion',
        'test_active_or_unowned_workspaces_are_refused[active]',
        'test_active_or_unowned_workspaces_are_refused[foreign-execution]',
        'test_active_or_unowned_workspaces_are_refused[foreign-retained]',
        'test_active_or_unowned_workspaces_are_refused[incomplete-xml]',
        'test_active_or_unowned_workspaces_are_refused[missing-xml]',
        'test_actual_cli_keeps_real_files_and_prunes_completed_receipts[output]',
        'test_actual_cli_keeps_real_files_and_prunes_completed_receipts[previous]',
        'test_actual_pytest_end_hook_prunes_synthetic_data_and_preserves_diagnostics[failed-owned]',
        'test_actual_pytest_end_hook_prunes_synthetic_data_and_preserves_diagnostics[passed-owned]',
        'test_actual_pytest_end_hook_prunes_synthetic_data_and_preserves_diagnostics[failed-default]',
        'test_actual_pytest_end_hook_prunes_synthetic_data_and_preserves_diagnostics[passed-default]',
        'test_actual_pytest_end_hook_prunes_synthetic_data_and_preserves_diagnostics[failed-external]',
        'test_actual_pytest_end_hook_prunes_synthetic_data_and_preserves_diagnostics[passed-external]',
        'test_default_pytest_workspaces_are_unique_and_preserve_previous_outputs',
        'test_explicit_pytest_workspace_is_preserved_without_creating_an_output_root',
        *{'test_verified_release_owner_defers_only_its_actual_pytest_workspace[' + status + ']' for status in ('0', '1')},
        *{'test_inherited_release_owner_cannot_defer_nested_pytest_cleanup[' + owner + ']' for owner in ('external', 'different-workspace')},
        'test_audit_examples_are_bounded',
        'test_changed_file_is_preserved_and_partial_failure_is_audited',
        'test_expired_cleanup_manifests_keep_latest_two_and_pending_data',
        'test_finished_synthetic_receipts_are_pruned_with_bounded_audit[extracted.json]',
        'test_finished_synthetic_receipts_are_pruned_with_bounded_audit[receipt.json]',
        'test_focused_results_require_finished_log_and_complete_xml[active]',
        'test_focused_results_require_finished_log_and_complete_xml[finished]',
        'test_focused_results_require_finished_log_and_complete_xml[partial-xml]',
        'test_junction_or_symlink_never_deletes_foreign_receipts',
        'test_missing_runtime_negative_fixture_is_still_synthetic',
        'test_startup_cleanup_ignores_unfinished_outputs',
        'test_unclassified_cleanup_manifests_are_preserved[count]',
        'test_unclassified_cleanup_manifests_are_preserved[invalid-json]',
        'test_unclassified_cleanup_manifests_are_preserved[outside]',
        'test_unclassified_cleanup_manifests_are_preserved[root-list]',
        'test_unclassified_cleanup_manifests_are_preserved[unknown-name]',
        'test_unclassified_or_real_artifacts_are_preserved[foreign-runtime]',
        'test_unclassified_or_real_artifacts_are_preserved[invalid-json]',
        'test_unclassified_or_real_artifacts_are_preserved[missing-runtime]',
        'test_unclassified_or_real_artifacts_are_preserved[nested-folder]',
        'test_unclassified_or_real_artifacts_are_preserved[real-zip]',
        'test_unclassified_or_real_artifacts_are_preserved[unknown-name]',
        'test_unclassified_or_real_artifacts_are_preserved[unowned-folder]',
        'test_unfinished_pytest_sessions_are_not_pruned[2]',
        'test_unfinished_pytest_sessions_are_not_pruned[3]',
        'test_unfinished_pytest_sessions_are_not_pruned[4]',
        'test_unfinished_pytest_sessions_are_not_pruned[5]',
        'test_unfinished_pytest_sessions_are_not_pruned[False]',
    },
    'test_sdk_profile_consumers': {
        *{'test_actual_original_and_native_sdk_profile_match[' + name + ']' for name in SDK_PROFILE_SCENARIOS},
        *{'test_sdk_profile_requires_complete_values_runtime_and_closures[' + damage + ']' for damage in SDK_PROFILE_DAMAGES},
        *{'test_sdk_profile_requires_complete_values_runtime_and_closures[' + damage + ']' for damage in ('upload-range', 'upload-session', 'upload-event', 'upload-clock')},
        *{'test_sdk_profile_requires_actual_source_identity[' + damage + ']' for damage in SDK_SOURCE_DAMAGES},
        *{'test_cancelled_sdk_observed_import_variants_preserve_approved_bytes[' + value + ']' for value in ('False', 'True')},
        *{'test_portable_sdk_profile_refuses_partial_receipts[' + side + ']' for side in ('source', 'native')},
    },
    'test_permission_presets_consumers': {
        *{'test_historical_source_native_permission_presets_complete_observations[' + name + ']' for name in PERMISSION_PRESET_NAMES},
        *{'test_permission_presets_requires_complete_observations_and_owned_runtime[' + damage + ']' for damage in PERMISSION_PRESET_DAMAGES},
        *{'test_historical_permission_receipt_requires_pinned_guarded_inputs[' + damage + ']' for damage in PERMISSION_SOURCE_DAMAGES},
        'test_permission_presets_extracted_requires_independently_approved_imports',
        *{'test_permission_presets_complete_digest_refuses_missing_group[' + group + ']' for group in ('lifecycle', 'domain')},
        'test_permission_presets_selected_interpreter_must_belong_to_root',
        *{'test_portable_permission_presets_refuses_partial_receipts[' + side + ']' for side in ('source', 'native')},
    },
    'test_llm_config_consumers': {
        *{'test_actual_original_and_native_llm_config_match[' + name + ']' for name in LLM_CONFIG_NAMES},
        *{'test_llm_config_requires_complete_values_and_runtime[' + damage + ']' for damage in ('config', 'boolean', 'max-null', 'reason-null', 'same', 'same-stop', 'input', 'after-change', 'error', 'code', 'hook', 'signal', 'trace', 'tail', 'duplicate', 'order', 'type', 'unknown', 'root', 'python', 'executable', 'module', 'bytes', 'group-missing', 'group-rows', 'group-root', 'group-executable', 'group-module')},
        *{'test_llm_config_source_identity_is_required[' + damage + ']' for damage in ('pin','node','inputs','bytes')},
        *{'test_portable_llm_config_refuses_partial_receipts[' + side + ']' for side in ('source','native')},
    },
    'test_win32_stat_consumers': {
        *{'test_actual_original_and_native_windows_stat_match[' + name.encode('unicode_escape').decode('ascii') + ']' for name in WIN32_STAT_NAMES},
        *{'test_windows_stat_requires_complete_values_and_handle_ownership[' + damage + ']' for damage in (
            'stat-version', 'lstat-version', 'directory-size', 'change-time', 'file-identity', 'missing', 'order',
            'row', 'unknown', 'size-type', 'module', 'bytes', 'root', 'python', 'executable', 'workspace',
            'probe-count', 'handle-leak', 'failure-missing', 'failure-code', 'failure-close', 'failure-order', 'failure-type')},
        *{'test_windows_stat_requires_actual_source_identity[' + damage + ']' for damage in ('pin', 'node', 'inputs', 'bytes')},
        *{'test_portable_windows_stat_refuses_partial_receipts[' + side + ']' for side in ('source', 'native')},
    },
    'test_llm_prepared_consumers': {
        *{'test_actual_original_and_native_llm_prepared_match[' + name + ']' for name in LLM_PREPARED_NAMES},
        *{'test_llm_prepared_requires_complete_values_and_runtime[' + damage + ']' for damage in ('config', 'boolean', 'defaults', 'context', 'error', 'dispatch', 'trace', 'replay', 'signal', 'frozen', 'header', 'empty', 'message-form', 'message-split', 'tail', 'duplicate', 'order', 'type', 'root', 'python', 'executable', 'module', 'bytes', 'group-missing', 'group-rows', 'group-root', 'group-executable', 'group-module')},
        *{'test_llm_prepared_source_identity_is_required[' + damage + ']' for damage in ('pin','node','inputs','bytes')},
        'test_llm_prepared_source_message_identity_retains_uuid_shape',
        *{'test_portable_llm_prepared_refuses_partial_receipts[' + side + ']' for side in ('source','native')},
    },
    'test_llm_metadata_consumers': {
        *{'test_actual_original_and_native_llm_metadata_match[' + name + ']' for name in LLM_METADATA_NAMES},
        *{'test_llm_metadata_requires_complete_values_and_runtime[' + damage + ']' for damage in ('model', 'context', 'reasoning', 'description', 'max-tokens', 'modalities', 'trace', 'tail', 'duplicate', 'order', 'type', 'root', 'python', 'executable', 'module', 'bytes', 'group-missing', 'group-rows', 'group-root', 'group-executable', 'group-module')},
        *{'test_llm_metadata_source_identity_is_required[' + damage + ']' for damage in ('pin', 'node', 'inputs', 'bytes')},
        *{'test_portable_llm_metadata_refuses_partial_receipts[' + side + ']' for side in ('source', 'native')},
    },

    'test_canonical_llm_consumers': {
        *{'test_historical_source_and_native_llm_compatibility_match[' + name + ']' for name in CANONICAL_LLM_NAMES},
        *{'test_canonical_llm_requires_complete_values_identity_and_runtime[' + damage + ']' for damage in ('request', 'event', 'tool-id', 'message-form', 'message-split', 'message-cross-fixture', 'retry-form', 'retry-split', 'retry-cross-fixture', 'tail', 'duplicate', 'order', 'type', 'root', 'python', 'executable', 'module', 'bytes', 'group-missing', 'group-rows', 'group-root', 'group-executable', 'group-module')},
        *{'test_canonical_llm_source_identity_is_required[' + damage + ']' for damage in ('pin', 'node', 'inputs', 'bytes')},
        *{'test_portable_canonical_llm_refuses_partial_receipts[' + side + ']' for side in ('source', 'native')},
        'test_literal_identity_marker_remains_a_literal_value',
        'test_source_message_identity_retains_uuid_shape',
    },

    'test_jsonl_sharing_consumers': {
        *{'test_actual_original_and_native_jsonl_shared_readers_match[' + name + ']' for name in SHARING_NAMES},
        *{'test_jsonl_sharing_receipt_requires_complete_values_and_runtime[' + damage + ']' for damage in (
            'header', 'event', 'raw', 'filename', 'tail', 'duplicate', 'order', 'revision', 'root', 'python', 'executable', 'module', 'bytes')},
        *{'test_jsonl_sharing_source_identity_is_required[' + damage + ']' for damage in ('pin', 'node', 'inputs', 'bytes')},
        *{'test_portable_jsonl_sharing_refuses_partial_receipts[' + side + ']' for side in ('source', 'native')},
        'test_real_exclusive_holder_remains_a_sharing_error',
        'test_reader_close_releases_actual_handle_for_exclusive_owner',
        'test_missing_shared_reader_stays_file_not_found',
        'test_shared_reader_handles_long_owned_paths',
        'test_reused_physical_fixtures_keep_complete_revisions_and_bytes',
        'test_reused_fixtures_reject_changed_revision_without_rewriting_data',
        'test_reused_fixtures_require_original_workspace',
    },
    'test_deepseek_capture_consumers': {
        *{'test_actual_deepseek_capture_matches_source[' + name + ']' for name in DEEPSEEK_CAPTURE_NAMES},
        *{'test_deepseek_capture_receipt_requires_complete_rows_and_runtime[' + damage + ']' for damage in ('config-name', 'config-message', 'error-name', 'error-message', 'failure-message', 'error-code', 'file-message', 'file-failure', 'file-quota', 'file-status', 'settings-model', 'settings-provider', 'settings-retry', 'stream', 'serialization', 'usage', 'request-body', 'accepted', 'origin', 'retry-failure', 'retry-delay', 'retry-policy', 'retry-number', 'retry-split', 'retry-shared', 'retry-form', 'tail', 'duplicate', 'root', 'python', 'executable', 'module', 'bytes')},
        *{'test_deepseek_capture_source_identity_is_required[' + damage + ']' for damage in ('pin', 'node', 'inputs', 'bytes')},
        'test_actual_retry_ids_may_change_without_splitting_or_merging_chains',
        *{'test_actual_loopback_origin_keeps_listener_and_endpoint_relation[' + mode + ']' for mode in ('renamed', 'host', 'configured', 'bool')},
        *{'test_portable_deepseek_capture_cli_refuses_partial_receipts[' + side + ']' for side in ('source', 'native')},
    },
    'test_deepseek_error_consumers': {
        *{'test_actual_deepseek_complete_http_failures_match_source[' + name + ']' for name in DEEPSEEK_ERROR_NAMES},
        *{'test_deepseek_error_receipt_requires_complete_rows_and_runtime[' + damage + ']' for damage in (
            'error-name', 'error-message', 'failure-message', 'error-code', 'status', 'retry-after',
            'request-id', 'preview', 'surrogate', 'timer', 'fraction', 'chunk', 'request-body',
            'tail', 'duplicate', 'root', 'python', 'executable', 'module', 'bytes')},
        *{'test_deepseek_error_source_identity_is_required[' + damage + ']' for damage in ('pin', 'node', 'inputs', 'bytes')},
        *{'test_actual_retry_hint_keeps_json_numeric_value[' + spelling + ']' for spelling in ('native-float', 'source-float', 'fraction')},
        *{'test_portable_deepseek_error_cli_refuses_partial_receipts[' + side + ']' for side in ('source', 'native')},
    },
    'test_release_collection': {
        'test_current_manifest_resolves_actual_collected_parameters',
        *{'test_actual_collection_guards_parameter_instances_before_test_bodies[' + damage + ']'
          for damage in ('none', 'stale-parameter', 'deselected', 'duplicate')},
    },
    'test_release_external_workspace': {
        'test_mapped_external_finished_case_prunes_only_synthetic_receipt',
        'test_repository_temp_is_rejected_before_pytest_or_allocation',
        *{'test_external_mapping_refuses_foreign_execution[' + damage + ']'
          for damage in ('wrong-parent', 'wrong-format', 'nested', 'sibling')},
    },
    'test_release_workspace': {
        *{'test_normal_failed_pytest_status_survives_secondary_housekeeping_failure[' + failure + ']' for failure in ('retention', 'cleanup-audit')},
        *{'test_actual_release_pytest_exits_before_owned_artifact_cleanup[' + outcome + ']' for outcome in ('passed', 'failed')},
        'test_retention_error_never_hides_primary_regression_failure[passed]',
        'test_retention_error_never_hides_primary_regression_failure[failed]',
        'test_actual_release_process_preserves_exit_status_and_logs[0]',
        'test_actual_release_process_preserves_exit_status_and_logs[7]',
        'test_actual_timeout_retires_redirector_descendants_before_workspace_move',
        *{'test_short_pytest_workspace_retains_owned_success_and_failure_artifacts[' + outcome + '-' + budget + ']'
          for outcome in ('passed', 'failed') for budget in ('None', '7200')},
        *{'test_regression_budget_is_optional_cli_configuration[' + value + ']' for value in ('arguments0-None', 'arguments1-7200')},
        *{'test_regression_budget_cli_rejects_invalid_seconds[' + value + ']' for value in ('0', '-1', '1.5', 'invalid')},
        'test_short_pytest_workspace_runs_actual_shared_checkpoint_git_consumer',
        'test_failure_trace_is_retained_before_pytest_summary',
    },
    'test_runtime_full_request_consumers': {
        *{'test_actual_complete_agent_model_requests_match_source[' + name + ']' for name in FULL_REQUEST_NAMES},
        *{'test_full_request_receipt_requires_complete_graph_and_runtime[' + damage + ']' for damage in (
            'provider', 'system', 'tools', 'assistant-alias', 'token-alias', 'reasoning-alias',
            'message-owner', 'signal-owner', 'signal-state', 'tail', 'duplicate', 'root', 'python', 'executable', 'module', 'bytes')},
        *{'test_full_request_source_identity_is_required[' + damage + ']' for damage in ('pin', 'node', 'inputs', 'bytes')},
        *{'test_portable_full_request_cli_refuses_partial_receipts[' + side + ']' for side in ('source', 'native')},
        *{'test_actual_fixed_parameter_adapter_keeps_python_boundary_arguments[' + configuration + ']' for configuration in ('max-tokens', 'reasoning', 'both')},
    },
    'test_session_restore_sign_consumers': {
        *{'test_actual_public_session_restore_numeric_values_match_source[' + name + ']' for name in RESTORE_SIGN_NAMES},
        *{'test_session_restore_sign_receipt_requires_numeric_identity_and_runtime[' + damage + ']' for damage in (
            'accepted', 'signed-zero', 'input-value', 'safe-integer', 'error-text',
            'missing-case', 'duplicate', 'root', 'python', 'executable', 'module', 'module-bytes')},
        *{'test_session_restore_sign_source_identity_is_required[' + damage + ']' for damage in ('pin', 'node', 'inputs', 'bytes')},
        *{'test_portable_restore_sign_cli_refuses_partial_receipts[' + side + ']' for side in ('source', 'native')},
        *{'test_restored_header_signed_zero_survives_public_consumers[' + consumer + '-' + field + '-' + attribute + ']' for consumer in ('attribute', 'copy', 'deepcopy', 'export')
            for field, attribute in (('version', 'version'), ('createdAt', 'created_at'), ('delegationDepth', 'delegation_depth'))},
    },
    'test_session_diagnostic_consumers': {
        *{'test_actual_public_session_admission_diagnostics_match_source[' + name + ']' for name in DIAGNOSTIC_NAMES},
        *{'test_session_diagnostic_receipt_requires_exact_errors_and_runtime[' + damage + ']' for damage in (
            'accepted', 'error-name', 'error-text', 'lossless-first', 'restore-negative-zero',
            'missing-case', 'duplicate', 'root', 'python', 'executable', 'module', 'module-bytes')},
        *{'test_session_diagnostic_source_identity_is_required[' + damage + ']' for damage in ('pin', 'node', 'inputs', 'bytes')},
        *{'test_portable_diagnostic_cli_refuses_partial_receipts[' + side + ']' for side in ('source', 'native')},
    },
    'test_session_number_consumers': {
        *{'test_actual_public_session_number_and_frozen_metadata_match_source[' + name + ']' for name in NUMBER_NAMES},
        *{'test_session_number_receipt_requires_complete_metadata_and_runtime[' + damage + ']' for damage in (
            'outcome', 'header-field', 'header-mutation', 'nested-mutation', 'input-mutation',
            'clone-missing', 'clone-deep', 'clone-shallow', 'clone-original',
            'missing-case', 'duplicate', 'root', 'python', 'executable', 'module', 'module-bytes')},
        *{'test_session_number_source_identity_is_required[' + damage + ']' for damage in ('pin', 'node', 'inputs', 'bytes')},
        *{'test_portable_number_cli_refuses_partial_receipts[' + side + ']' for side in ('source', 'native')},
        *{'test_published_header_copies_and_exports_preserve_source_ownership[' + action + ']' for action in ('copy', 'deepcopy', 'export', 'delete')},
    },
    'test_javascript_initial_consumers': {
        *{'test_actual_entry_exit_precedes_initial_write_failure[' + name + ']' for name in INITIAL_NAMES},
        *{'test_initial_receipt_requires_complete_outcome_and_ownership[' + damage + ']' for damage in (
            'outcome', 'cancel', 'late-event', 'child', 'exit', 'admitted', 'entry', 'emission', 'first',
            'disposed', 'tail', 'duplicate', 'root', 'python', 'executable', 'module', 'bytes', 'asset-missing', 'asset-bytes')},
        *{'test_initial_source_identity_is_required[' + damage + ']' for damage in ('pin', 'node', 'inputs', 'bytes')},
        *{'test_portable_initial_cli_refuses_partial_receipts[' + side + ']' for side in ('source', 'native')},
        *{'test_live_initial_pipe_failure_keeps_original_identity[' + error + ']' for error in ('BrokenPipeError', 'ConnectionResetError')},
        *{'test_exited_initial_pipe_failure_uses_recorded_physical_outcome[' + error + ']' for error in ('BrokenPipeError', 'ConnectionResetError')},
    },
    'test_javascript_errors_consumers': {
        *{'test_historical_original_and_native_javascript_error_boundaries_match[' + name + ']' for name in ERROR_NAMES},
        *{'test_javascript_error_receipt_requires_complete_values_and_owned_runtime[' + damage + ']' for damage in JS_ERROR_DAMAGES},
        *{'test_javascript_error_source_requires_pinned_complete_inputs[' + damage + ']' for damage in JS_ERROR_SOURCE_DAMAGES},
        *{'test_portable_javascript_errors_refuses_partial_receipts[' + side + ']' for side in ('source', 'native')},
        'test_extracted_javascript_errors_requires_independently_approved_assets',
    },
    'test_persistence_read_consumers': {
        *{'test_actual_canonical_persistence_numeric_and_cancelled_reads_match_source[' + name + ']' for name in READ_NAMES},
        *{'test_persistence_read_receipt_refuses_lost_semantics_and_foreign_runtime[' + damage + ']' for damage in (
            'outcome', 'signal', 'after-read', 'queue', 'legacy', 'cancel-priority', 'reason', 'missing-case',
            'duplicate', 'root', 'python', 'executable', 'module', 'module-bytes', 'asset-bytes')},
        *{'test_persistence_read_source_identity_is_required[' + damage + ']' for damage in ('pin', 'node', 'inputs', 'bytes')},
        'test_portable_read_cli_refuses_partial_receipts[source]',
        'test_portable_read_cli_refuses_partial_receipts[native]',
    },
    'test_runtime_observer_interpreter_identity': {
        'test_unselected_in_tree_interpreter_is_refused_even_with_identical_bytes[selected-context]',
        'test_unselected_in_tree_interpreter_is_refused_even_with_identical_bytes[selected-ready]',
        'test_unselected_in_tree_interpreter_is_refused_even_with_identical_bytes[selected-workflow]',
        'test_unselected_in_tree_interpreter_is_refused_even_with_identical_bytes[selected-read]',
        'test_unselected_in_tree_interpreter_is_refused_even_with_identical_bytes[selected-initial]',
        'test_unselected_in_tree_interpreter_is_refused_even_with_identical_bytes[selected-number]',
        'test_unselected_in_tree_interpreter_is_refused_even_with_identical_bytes[selected-diagnostic]',
        'test_unselected_in_tree_interpreter_is_refused_even_with_identical_bytes[selected-restore-sign]',
        'test_unselected_in_tree_interpreter_is_refused_even_with_identical_bytes[selected-full-request]',
        'test_unselected_in_tree_interpreter_is_refused_even_with_identical_bytes[selected-deepseek-error]',
        'test_unselected_in_tree_interpreter_is_refused_even_with_identical_bytes[selected-deepseek-capture]',
        'test_unselected_in_tree_interpreter_is_refused_even_with_identical_bytes[extracted-context]',
        'test_unselected_in_tree_interpreter_is_refused_even_with_identical_bytes[extracted-ready]',
        'test_unselected_in_tree_interpreter_is_refused_even_with_identical_bytes[extracted-workflow]',
        'test_unselected_in_tree_interpreter_is_refused_even_with_identical_bytes[extracted-read]',
        'test_unselected_in_tree_interpreter_is_refused_even_with_identical_bytes[extracted-initial]',
        'test_unselected_in_tree_interpreter_is_refused_even_with_identical_bytes[extracted-number]',
        'test_unselected_in_tree_interpreter_is_refused_even_with_identical_bytes[extracted-diagnostic]',
        'test_unselected_in_tree_interpreter_is_refused_even_with_identical_bytes[extracted-restore-sign]',
        'test_unselected_in_tree_interpreter_is_refused_even_with_identical_bytes[extracted-full-request]',
        'test_unselected_in_tree_interpreter_is_refused_even_with_identical_bytes[extracted-deepseek-error]',
        'test_unselected_in_tree_interpreter_is_refused_even_with_identical_bytes[extracted-deepseek-capture]',
    },
    "test_javascript_ready_consumers": {
        "test_actual_held_ready_crosses_exit_before_admission[held-ready-exit]",
        "test_actual_held_ready_crosses_exit_before_admission[cancel-before-held-ready-exit]",
        "test_ready_receipt_requires_complete_outcome_and_ownership[outcome]",
        "test_ready_receipt_requires_complete_outcome_and_ownership[cancel]",
        "test_ready_receipt_requires_complete_outcome_and_ownership[late-event]",
        "test_ready_receipt_requires_complete_outcome_and_ownership[child]",
        "test_ready_receipt_requires_complete_outcome_and_ownership[exit]",
        "test_ready_receipt_requires_complete_outcome_and_ownership[admitted]",
        "test_ready_receipt_requires_complete_outcome_and_ownership[first]",
        "test_ready_receipt_requires_complete_outcome_and_ownership[disposed]",
        "test_ready_receipt_requires_complete_outcome_and_ownership[tail]",
        "test_ready_receipt_requires_complete_outcome_and_ownership[duplicate]",
        "test_ready_receipt_requires_complete_outcome_and_ownership[root]",
        "test_ready_receipt_requires_complete_outcome_and_ownership[python]",
        "test_ready_receipt_requires_complete_outcome_and_ownership[executable]",
        "test_ready_receipt_requires_complete_outcome_and_ownership[module]",
        "test_ready_receipt_requires_complete_outcome_and_ownership[bytes]",
        "test_ready_receipt_requires_complete_outcome_and_ownership[asset-missing]",
        "test_ready_receipt_requires_complete_outcome_and_ownership[asset-bytes]",
        "test_ready_source_identity_is_required[pin]",
        "test_ready_source_identity_is_required[node]",
        "test_ready_source_identity_is_required[inputs]",
        "test_ready_source_identity_is_required[bytes]",
        "test_portable_ready_cli_refuses_partial_receipts[source]",
        "test_portable_ready_cli_refuses_partial_receipts[native]",
    },
    "test_http_redirect_fixture_lifetime": {"test_actual_redirect_fixture_never_sends_empty_response_body"},
    "test_runtime_context_consumers": {
        "test_model_tool_next_step_retains_complete_attributed_context[change]",
        "test_model_tool_next_step_retains_complete_attributed_context[clear]",
        "test_model_tool_next_step_retains_complete_attributed_context[same]",
        "test_model_tool_next_step_retains_complete_attributed_context[empty]",
        "test_runtime_context_receipt_rejects_lost_messages_or_foreign_runtime[attribution]",
        "test_runtime_context_receipt_rejects_lost_messages_or_foreign_runtime[second-step]",
        "test_runtime_context_receipt_rejects_lost_messages_or_foreign_runtime[clear]",
        "test_runtime_context_receipt_rejects_lost_messages_or_foreign_runtime[unchanged-duplicate]",
        "test_runtime_context_receipt_rejects_lost_messages_or_foreign_runtime[identity-correlation]",
        "test_runtime_context_receipt_rejects_lost_messages_or_foreign_runtime[snapshot]",
        "test_runtime_context_receipt_rejects_lost_messages_or_foreign_runtime[missing-request]",
        "test_runtime_context_receipt_rejects_lost_messages_or_foreign_runtime[missing-case]",
        "test_runtime_context_receipt_rejects_lost_messages_or_foreign_runtime[duplicate]",
        "test_runtime_context_receipt_rejects_lost_messages_or_foreign_runtime[root]",
        "test_runtime_context_receipt_rejects_lost_messages_or_foreign_runtime[python]",
        "test_runtime_context_receipt_rejects_lost_messages_or_foreign_runtime[executable]",
        "test_runtime_context_receipt_rejects_lost_messages_or_foreign_runtime[module]",
        "test_runtime_context_receipt_rejects_lost_messages_or_foreign_runtime[module-path]",
        "test_runtime_context_receipt_rejects_lost_messages_or_foreign_runtime[module-bytes]",
        "test_runtime_context_source_identity_is_required[pin]",
        "test_runtime_context_source_identity_is_required[node]",
        "test_runtime_context_source_identity_is_required[inputs]",
        "test_runtime_context_source_identity_is_required[guard-bytes]",
    },
    "test_javascript_runtime": {
        "test_actual_process_exit_remains_distinct_from_protocol_failure[exit]",
        "test_actual_process_exit_remains_distinct_from_protocol_failure[protocol]",
        "test_actual_engine_executes_language_promises_and_two_realms[closure-loop]",
        "test_actual_engine_executes_language_promises_and_two_realms[host-realm]",
        "test_actual_engine_executes_language_promises_and_two_realms[large-result]",
        "test_actual_engine_executes_language_promises_and_two_realms[promise-await]",
        "test_actual_engine_executes_language_promises_and_two_realms[unicode-language]",
        "test_build_refuses_unpinned_or_injected_archive_inputs[archive-bytes]",
        "test_build_refuses_unpinned_or_injected_archive_inputs[extra-header]",
        "test_build_refuses_unpinned_or_injected_archive_inputs[extracted-bytes]",
        "test_build_refuses_unpinned_or_injected_archive_inputs[traversal]",
        "test_build_refuses_unpinned_or_injected_archive_inputs[wrong-prefix]",
        "test_cancel_during_spawn_waits_for_owned_process_cleanup",
        "test_initial_cpu_slice_is_interrupted_without_blocking_host_loop",
        "test_modified_private_resource_is_refused_before_execution[MinGW-COPYING.winpthreads.txt]",
        "test_modified_private_resource_is_refused_before_execution[QUICKJS-NOTICES.txt]",
        "test_modified_private_resource_is_refused_before_execution[build-provenance.json]",
        "test_modified_private_resource_is_refused_before_execution[dsh_js_worker.exe]",
        "test_modified_private_resource_is_refused_before_execution[runtime.json]",
        "test_only_source_worker_temp_environment_is_forwarded",
        "test_parser_compiles_without_executing[for(;;){}]",
        "test_parser_compiles_without_executing[return {value:await Promise.resolve(7)}]",
        "test_parser_compiles_without_executing[throw new Error(\"not executed\")]",
        "test_provider_unload_owns_late_spawn_and_refuses_new_work",
        "test_startup_cancel_does_not_execute_body_and_disposal_is_shared",
        "test_unsettled_async_body_is_physically_terminated_on_owner_unload[await Promise.resolve(); for(;;){}]",
        "test_unsettled_async_body_is_physically_terminated_on_owner_unload[await new Promise(()=>{})]",
    },
    "test_preflight_copy_retention": {
        *{'test_completed_client_copies_require_both_recorded_hashes[' + damage + ']'
          for damage in ('unchanged', 'changed-copy', 'changed-original')},
        *{'test_completed_preflight_supports_recorded_case_generations[' + generation + ']'
          for generation in ('legacy', 'current')},
        'test_completed_preflight_prunes_only_unchanged_reconstructible_copies',
        *{'test_unfinished_unowned_or_changed_preflight_inputs_stay_retained[' + damage + ']'
          for damage in ('missing-case', 'duplicate-case', 'failed-case', 'skipped-case', 'unfinished', 'active', 'changed-original', 'external-owner')},
        *{'test_previous_preflight_maintenance_requires_completed_release_state[' + state + ']'
          for state in ('passed', 'failed', 'running', 'missing')},
        'test_preflight_copy_changed_after_classification_is_preserved',
        *{'test_malformed_frozen_preflight_manifest_never_deletes_copies[' + damage + ']'
          for damage in ('wrong-type', 'aliased-input')},
        *{'test_actual_maintenance_cli_prunes_completed_preflight_copies[' + mode + ']'
          for mode in ('previous', 'output')},
        'test_finished_case_cleanup_does_not_touch_next_active_case',
        *{'test_finished_case_cleanup_rejects_owner_and_source_changes[' + damage + ']'
          for damage in ('foreign-workspace', 'nested-case', 'unknown-case', 'changed-original', 'invalid-hash')},
        *{'test_active_release_preflight_snapshot_requires_frozen_owner[' + damage + ']'
          for damage in ('none', 'execution-owner', 'retained-owner', 'changed-original')},
        *{'test_actual_fixture_prunes_between_tests_and_after_failed_body[' + str(owned) + '-' + str(failed) + ']'
          for owned in (False, True) for failed in (False, True)},
    },
    "test_windows_confined_console": {
        'test_confined_console_retains_state_unicode_and_actual_write_boundary',
        'test_confined_console_timeout_and_cancel_close_owned_jobs',
        'test_confined_pipe_runner_has_no_console_and_retains_captured_stdio',
        *{'test_startup_nonce_requires_its_own_live_output_line[' + observation + ']'
          for observation in ('own-output-line', 'input-echo', 'prefixed-token', 'exited-before-ready')},
    },
    "test_workflow_session_boundary": {
        *{'test_dropped_child_observation_requires_result_semantics_and_disposal[' + order + '-' + semantic + ']'
          for order in ('semantic-first', 'dispose-first') for semantic in ('agent-end', 'log')},
        'test_duplicate_disposal_never_satisfies_another_owned_child',
        'test_semantics_and_disposal_without_terminal_result_never_complete',
        'test_recorded_frame_and_snapshot_do_not_alias_mutable_transport_payload',
        *{'test_invalid_expected_disposal_count_is_refused[' + value + ']' for value in ('-1', 'True', '1')},
    },
    "test_javascript_workflow_session": {
        "test_retained_session_against_sealed_old_worker[death-before-provider-publication]",
        "test_retained_session_against_sealed_old_worker[death-after-child-publication]",
        "test_retained_session_against_sealed_old_worker[death-after-result]",
        "test_retained_session_against_sealed_old_worker[cancel-before-process-death]",
        "test_retained_session_against_sealed_old_worker[active-child-cancel]",
        "test_retained_session_against_sealed_old_worker[bad-option]",
        "test_retained_session_against_sealed_old_worker[bad-parallel]",
        "test_retained_session_against_sealed_old_worker[bad-pipeline]",
        "test_retained_session_against_sealed_old_worker[bad-prompt]",
        "test_retained_session_against_sealed_old_worker[bad-schema-exotic]",
        "test_retained_session_against_sealed_old_worker[bad-schema]",
        "test_retained_session_against_sealed_old_worker[child-blocks]",
        "test_retained_session_against_sealed_old_worker[child-route]",
        "test_retained_session_against_sealed_old_worker[child-schema]",
        "test_retained_session_against_sealed_old_worker[child-stop-failed]",
        "test_retained_session_against_sealed_old_worker[child-text]",
        "test_retained_session_against_sealed_old_worker[child-total-cap]",
        "test_retained_session_against_sealed_old_worker[child-unhonored-schema]",
        "test_retained_session_against_sealed_old_worker[dropped-child-after-result]",
        "test_retained_session_against_sealed_old_worker[dropped-child-continuation]",
        "test_retained_session_against_sealed_old_worker[empty-combinators]",
        "test_retained_session_against_sealed_old_worker[host-intrinsic-string]",
        "test_retained_session_against_sealed_old_worker[host-realm-schema]",
        "test_retained_session_against_sealed_old_worker[intrinsic-descriptor]",
        "test_retained_session_against_sealed_old_worker[intrinsic-strings]",
        "test_retained_session_against_sealed_old_worker[item-cap]",
        "test_retained_session_against_sealed_old_worker[parallel-children]",
        "test_retained_session_against_sealed_old_worker[parallel-ordinary-failure]",
        "test_retained_session_against_sealed_old_worker[pipeline-children]",
        "test_retained_session_against_sealed_old_worker[pipeline-ordinary-failure]",
        "test_retained_session_against_sealed_old_worker[pre-go-cancel]",
        "test_retained_session_against_sealed_old_worker[renamed-intrinsic-schema]",
        "test_retained_session_against_sealed_old_worker[signed-zero]",
        "test_retained_session_against_sealed_old_worker[spoof-intrinsic-schema]",
        "test_corrupt_source_session_resources_are_refused[SOURCE-LICENSE]",
        "test_corrupt_source_session_resources_are_refused[build-provenance.json]",
        "test_corrupt_source_session_resources_are_refused[driver.js]",
        "test_corrupt_source_session_resources_are_refused[source.js]",
        "test_corrupt_source_session_resources_are_refused[workflow.json]",
        "test_owner_unload_physically_terminates_unsettled_source_session",
    },
    "test_javascript_workflow_host": {
        "test_retained_workflow_host_against_immutable_old_source[death-before-provider-publication]",
        "test_retained_workflow_host_against_immutable_old_source[death-after-child-publication]",
        "test_retained_workflow_host_against_immutable_old_source[death-after-result]",
        "test_retained_workflow_host_against_immutable_old_source[cancel-before-process-death]",
        "test_retained_workflow_host_against_immutable_old_source[active-child-cancel]",
        "test_retained_workflow_host_against_immutable_old_source[bad-option]",
        "test_retained_workflow_host_against_immutable_old_source[bad-parallel]",
        "test_retained_workflow_host_against_immutable_old_source[bad-pipeline]",
        "test_retained_workflow_host_against_immutable_old_source[bad-prompt]",
        "test_retained_workflow_host_against_immutable_old_source[bad-schema-exotic]",
        "test_retained_workflow_host_against_immutable_old_source[bad-schema]",
        "test_retained_workflow_host_against_immutable_old_source[child-blocks]",
        "test_retained_workflow_host_against_immutable_old_source[child-route]",
        "test_retained_workflow_host_against_immutable_old_source[child-schema]",
        "test_retained_workflow_host_against_immutable_old_source[child-stop-failed]",
        "test_retained_workflow_host_against_immutable_old_source[child-text]",
        "test_retained_workflow_host_against_immutable_old_source[child-total-cap]",
        "test_retained_workflow_host_against_immutable_old_source[child-unhonored-schema]",
        "test_retained_workflow_host_against_immutable_old_source[dropped-child-after-result]",
        "test_retained_workflow_host_against_immutable_old_source[dropped-child-continuation]",
        "test_retained_workflow_host_against_immutable_old_source[empty-combinators]",
        "test_retained_workflow_host_against_immutable_old_source[host-intrinsic-string]",
        "test_retained_workflow_host_against_immutable_old_source[host-realm-schema]",
        "test_retained_workflow_host_against_immutable_old_source[intrinsic-descriptor]",
        "test_retained_workflow_host_against_immutable_old_source[intrinsic-strings]",
        "test_retained_workflow_host_against_immutable_old_source[item-cap]",
        "test_retained_workflow_host_against_immutable_old_source[parallel-children]",
        "test_retained_workflow_host_against_immutable_old_source[parallel-ordinary-failure]",
        "test_retained_workflow_host_against_immutable_old_source[pipeline-children]",
        "test_retained_workflow_host_against_immutable_old_source[pipeline-ordinary-failure]",
        "test_retained_workflow_host_against_immutable_old_source[pre-go-cancel]",
        "test_retained_workflow_host_against_immutable_old_source[renamed-intrinsic-schema]",
        "test_retained_workflow_host_against_immutable_old_source[signed-zero]",
        "test_retained_workflow_host_against_immutable_old_source[spoof-intrinsic-schema]",
    },
    "test_javascript_workflow_consumers": {
        "test_cancellation_grace_physically_terminates_unsettled_script[await Promise.resolve();for(;;){}]",
        "test_cancellation_grace_physically_terminates_unsettled_script[await new Promise(()=>{})]",
        "test_held_javascript_run_starts_and_disposes_children_after_engine_unload",
        "test_late_provider_is_refused_before_slow_disposal_finishes",
        "test_missing_args_remain_javascript_undefined",
        "test_original_ralph_script_executes_without_native_translation[reports0-complete]",
        "test_original_ralph_script_executes_without_native_translation[reports1-blocked]",
        "test_original_ralph_script_executes_without_native_translation[reports2-complete]",
        "test_original_ralph_script_executes_without_native_translation[reports3-budget-limited]",
        "test_script_parse_fails_before_publication[export const meta = {};return 1]",
        "test_script_parse_fails_before_publication[return {]",
        "test_workflow_tool_executes_caller_functions_and_records_real_children",
    },
    'test_http_redirect_source': {
        *{'test_actual_source_redirect_method_body_headers_limit_and_abort_match[' + name + ']' for name in REDIRECT_NAMES},
        *{'test_redirect_receipt_refuses_incomplete_or_foreign_runtime[' + damage + ']' for damage in (
            'missing-module', 'changed-module', 'empty-closure', 'foreign-root', 'foreign-python', 'missing-row', 'duplicate-row', 'changed-row')},
    },
    'test_current_release_gate': {
        *{'test_extracted_native_search_requires_real_receipt[' + damage + ']'
          for damage in ('missing', 'workspace', 'binary-sha', 'module', 'grep', 'flag-type', 'version-exit')},
        *{'test_complete_frontend_and_settings_lanes_are_mandatory[' + damage + '-' + module + ']'
          for damage in ('omit', 'skip', 'duplicate', 'failure')
          for module in ('test_frontend_import', 'test_release_preflight', 'test_settings_remote', 'test_schema_parity',
            'test_app_source_contract', 'test_web_package_contract', 'test_settings.TestRegistration', 'test_cordis_1to1_advanced_parity')},
        *{'test_regression_requires_actual_pytest_class_method_identity[' + damage + ']'
          for damage in ('omit', 'skip', 'duplicate', 'failure', 'foreign-module', 'foreign-class')},
        'test_regression_refuses_ambiguous_class_method_identity',
        *{'test_extracted_complete_frontend_requires_frozen_build_record[' + damage + ']'
          for damage in ('missing-provenance', 'changed-provenance', 'missing-clients', 'client-count', 'build-digest')},
        'test_extracted_fs_values_accepts_complete_qualified_values',
        'test_extracted_subagent_model_accepts_complete_qualified_values',
        'test_extracted_unicode_carrier_accepts_complete_qualified_values',
        *{'test_extracted_tool_errors_requires_complete_values_and_runtime[' + damage + ']' for damage in TOOL_ERROR_DAMAGES + ('missing', 'source-missing', 'source-changed', 'source-file')},
        *{'test_extracted_tool_durable_requires_complete_values_and_runtime[' + damage + ']' for damage in TOOL_DURABLE_DAMAGES + ('receipt-missing', 'source-missing', 'source-changed', 'source-file')},
        *{'test_extracted_agent_dependencies_requires_complete_values_and_runtime[' + damage + ']' for damage in AGENT_DEPENDENCIES_DAMAGES + ('receipt-missing', 'source-missing', 'source-changed', 'source-file')},
        *{'test_extracted_ask_user_requires_complete_values_and_runtime[' + damage + ']' for damage in ASK_USER_DAMAGES + ('receipt-missing', 'source-missing', 'source-changed', 'source-file')},
        *{'test_extracted_subagent_model_requires_complete_values_and_runtime[' + damage + ']' for damage in SUBAGENT_MODEL_DAMAGES + ('receipt-missing', 'source-missing', 'source-changed', 'source-file')},
        *{'test_extracted_unicode_carrier_requires_complete_values_and_runtime[' + damage + ']' for damage in UNICODE_CARRIER_DAMAGES + ('receipt-missing', 'source-missing', 'source-changed', 'source-file')},
        *{'test_extracted_fs_values_requires_complete_values_and_runtime[' + damage + ']' for damage in FS_VALUES_DAMAGES + ('receipt-missing', 'source-missing', 'source-changed', 'source-file')},
        *{'test_extracted_message_values_requires_complete_values_and_runtime[' + damage + ']' for damage in MESSAGE_VALUES_DAMAGES + ('receipt-missing', 'source-missing', 'source-changed', 'source-file')},
        *{'test_tool_errors_consumer_lanes_are_mandatory[' + damage + ']' for damage in ('omit', 'skip', 'duplicate', 'failure')},
        *{'test_tool_durable_consumer_lanes_are_mandatory[' + damage + ']' for damage in ('omit', 'skip', 'duplicate', 'failure')},
        *{'test_agent_dependencies_consumer_lanes_are_mandatory[' + damage + ']' for damage in ('omit', 'skip', 'duplicate', 'failure')},
        *{'test_ask_user_consumer_lanes_are_mandatory[' + damage + ']' for damage in ('omit', 'skip', 'duplicate', 'failure')},
        *{'test_subagent_model_consumer_lanes_are_mandatory[' + damage + ']' for damage in ('omit', 'skip', 'duplicate', 'failure')},
        *{'test_unicode_carrier_consumer_lanes_are_mandatory[' + damage + ']' for damage in ('omit', 'skip', 'duplicate', 'failure')},
        *{'test_fs_values_consumer_lanes_are_mandatory[' + damage + ']' for damage in ('omit', 'skip', 'duplicate', 'failure')},
        *{'test_message_values_consumer_lanes_are_mandatory[' + damage + ']' for damage in ('omit', 'skip', 'duplicate', 'failure')},
        *{'test_extracted_host_lifecycle_requires_owned_complete_observations[' + damage + ']' for damage in ('missing', 'row', 'tail', 'order', 'module', 'fixture', 'root', 'python', 'executable', 'counter')},
        *{'test_extracted_permission_presets_requires_complete_values_and_runtime[' + damage + ']' for damage in PERMISSION_EXTRACTED_DAMAGES},
        *{'test_permission_presets_consumer_lanes_are_mandatory[' + damage + ']' for damage in ('omit', 'skip', 'duplicate', 'failure')},
        'test_process_artifact_retention_lanes_are_mandatory[omit]',
        'test_process_artifact_retention_lanes_are_mandatory[skip]',
        'test_process_artifact_retention_lanes_are_mandatory[duplicate]',
        'test_process_artifact_retention_lanes_are_mandatory[failure]',
        *{'test_extracted_sdk_profile_requires_complete_values_and_runtime[' + damage + ']' for damage in SDK_EXTRACTED_DAMAGES},
        *{'test_sdk_profile_consumer_lanes_are_mandatory[' + damage + ']' for damage in ('omit', 'skip', 'duplicate', 'failure')},
        *{'test_extracted_javascript_errors_requires_complete_values_and_assets[' + damage + ']' for damage in JS_ERROR_DAMAGES + ('missing', 'source-missing', 'source-changed', 'source-file')},
        *{'test_javascript_errors_consumer_lanes_are_mandatory[' + damage + ']' for damage in ('omit', 'skip', 'duplicate', 'failure')},
        *{'test_workflow_session_boundary_lanes_are_mandatory[' + damage + ']'
          for damage in ('omit', 'skip', 'duplicate', 'failure')},
        *{'test_preflight_copy_retention_lanes_are_mandatory[' + damage + ']'
          for damage in ('omit', 'skip', 'duplicate', 'failure')},
        *{'test_windows_confined_console_lanes_are_mandatory[' + damage + ']'
          for damage in ('omit', 'skip', 'duplicate', 'failure')},
        'test_required_regression_names_resolve_real_test_definitions',
        *{'test_plan_contract_lanes_are_mandatory[' + damage + ']'
          for damage in ('omit', 'skip', 'duplicate', 'failure')},
        *{'test_actual_pytest_unicode_lane_identity_remains_mandatory[' + damage + ']' for damage in ('none', 'omit', 'skip', 'duplicate', 'failure')},
        *{'test_extracted_llm_config_requires_complete_values_and_runtime[' + damage + ']' for damage in ('missing', 'source-missing', 'source-changed', 'module-changed', 'config', 'boolean', 'max-null', 'reason-null', 'same', 'same-stop', 'input', 'after-change', 'error', 'code', 'hook', 'signal', 'trace', 'tail', 'duplicate', 'order', 'type', 'unknown', 'root', 'python', 'executable', 'module', 'group-missing', 'group-rows', 'group-root', 'group-executable', 'group-module')},
        *{'test_llm_config_consumer_lanes_are_mandatory[' + damage + ']' for damage in ('omit','skip','duplicate','failure')},
        *{'test_extracted_windows_stat_requires_complete_values_and_runtime[' + damage + ']' for damage in (
            'missing', 'source-missing', 'source-hash', 'source-row', 'source-stamp', 'module-changed',
            'stat-version', 'lstat-version', 'directory-size', 'change-time', 'file-identity', 'missing-file',
            'order', 'row', 'unknown', 'size-type', 'module', 'root', 'python', 'executable', 'workspace',
            'probe-count', 'handle-leak', 'failure-missing', 'failure-code', 'failure-close', 'failure-order', 'failure-type')},
        *{'test_windows_stat_consumer_lanes_are_mandatory[' + damage + ']' for damage in ('omit', 'skip', 'duplicate', 'failure')},
        *{'test_extracted_llm_prepared_requires_complete_values_and_runtime[' + damage + ']' for damage in ('missing', 'source-missing', 'source-changed', 'module-changed', 'config', 'boolean', 'defaults', 'context', 'error', 'dispatch', 'trace', 'replay', 'signal', 'frozen', 'header', 'empty', 'message-form', 'message-split', 'tail', 'duplicate', 'order', 'type', 'root', 'python', 'executable', 'module', 'group-missing', 'group-rows', 'group-root', 'group-executable', 'group-module')},
        *{'test_llm_prepared_consumer_lanes_are_mandatory[' + damage + ']' for damage in ('omit','skip','duplicate','failure')},
        *{'test_extracted_llm_metadata_requires_complete_values_and_runtime[' + damage + ']' for damage in ('missing', 'source-missing', 'source-changed', 'module-changed', 'model', 'context', 'reasoning', 'description', 'max-tokens', 'modalities', 'trace', 'tail', 'duplicate', 'order', 'type', 'root', 'python', 'executable', 'module', 'group-missing', 'group-rows', 'group-root', 'group-executable', 'group-module')},
        *{'test_llm_metadata_consumer_lanes_are_mandatory[' + damage + ']' for damage in ('omit', 'skip', 'duplicate', 'failure')},
        *{'test_extracted_canonical_llm_requires_complete_values_and_runtime[' + damage + ']' for damage in ('missing', 'source-missing', 'source-changed', 'module-changed', 'request', 'event', 'tool-id', 'message-form', 'message-split', 'message-cross-fixture', 'retry-form', 'retry-split', 'retry-cross-fixture', 'tail', 'duplicate', 'order', 'type', 'root', 'python', 'executable', 'module', 'group-missing', 'group-rows', 'group-root', 'group-executable', 'group-module')},
        *{'test_canonical_llm_consumer_lanes_are_mandatory[' + damage + ']' for damage in ('omit','skip','duplicate','failure')},
        *{'test_extracted_jsonl_sharing_requires_complete_values_and_runtime[' + damage + ']' for damage in (
            'missing', 'source-missing', 'source-changed', 'module-missing', 'module-changed', 'root', 'python', 'executable',
            'header', 'event', 'raw', 'filename', 'tail', 'duplicate', 'order', 'revision')},
        *{'test_jsonl_sharing_consumer_lanes_are_mandatory[' + damage + ']' for damage in ('omit', 'skip', 'duplicate', 'failure')},
        *{'test_extracted_read_requires_source_assets_and_complete_observations[' + damage + ']' for damage in (
            'missing', 'source-missing', 'source-changed', 'module-missing', 'module-changed', 'assets-missing',
            'asset-changed', 'root', 'python', 'executable', 'tail', 'duplicate', 'outcome', 'after-read-result', 'signal', 'queue', 'legacy')},
        *{'test_read_consumer_lanes_are_mandatory[' + damage + ']' for damage in ('omit', 'skip', 'duplicate', 'failure')},
        *{'test_extracted_initial_requires_source_assets_and_complete_observations[' + damage + ']' for damage in (
            'missing', 'source-missing', 'source-changed', 'module-missing', 'module-changed', 'assets-missing',
            'asset-changed', 'root', 'python', 'executable', 'tail', 'duplicate', 'outcome', 'late-phase', 'entry', 'emission')},
        *{'test_extracted_number_requires_source_and_complete_metadata[' + damage + ']' for damage in (
            'missing', 'source-missing', 'source-changed', 'module-missing', 'module-changed', 'root',
            'python', 'executable', 'tail', 'duplicate', 'outcome', 'metadata', 'mutation', 'input',
            'clone-missing', 'clone-deep', 'clone-shallow', 'clone-original')},
        *{'test_number_consumer_lanes_are_mandatory[' + damage + ']' for damage in ('omit', 'skip', 'duplicate', 'failure')},
        *{'test_extracted_diagnostic_requires_exact_errors_and_source[' + damage + ']' for damage in (
            'missing', 'source-missing', 'source-changed', 'module-missing', 'module-changed', 'root',
            'python', 'executable', 'tail', 'duplicate', 'accepted', 'error-name', 'error-text', 'lossless-first', 'restore-negative-zero')},
        *{'test_diagnostic_consumer_lanes_are_mandatory[' + damage + ']' for damage in ('omit', 'skip', 'duplicate', 'failure')},
        *{'test_extracted_restore_sign_requires_numeric_identity_and_source[' + damage + ']' for damage in (
            'missing', 'source-missing', 'source-changed', 'module-missing', 'module-changed', 'root',
            'python', 'executable', 'tail', 'duplicate', 'accepted', 'signed-zero', 'input-value', 'safe-integer', 'error-text')},
        *{'test_restore_sign_consumer_lanes_are_mandatory[' + damage + ']' for damage in ('omit', 'skip', 'duplicate', 'failure')},
        *{'test_extracted_full_request_requires_complete_graph_and_source[' + damage + ']' for damage in (
            'missing', 'source-missing', 'source-changed', 'module-missing', 'module-changed', 'root',
            'python', 'executable', 'tail', 'duplicate', 'provider', 'assistant-alias', 'token-alias',
            'reasoning-alias', 'message-owner', 'signal-owner', 'signal-state')},
        *{'test_full_request_consumer_lanes_are_mandatory[' + damage + ']' for damage in ('omit', 'skip', 'duplicate', 'failure')},
        *{'test_extracted_deepseek_error_requires_complete_rows_and_source[' + damage + ']' for damage in (
            'missing', 'source-missing', 'source-changed', 'module-missing', 'module-changed',
            'root', 'python', 'executable', 'tail', 'duplicate', 'error-name', 'error-message',
            'failure-message', 'preview', 'surrogate', 'timer', 'fraction', 'chunk', 'request-body')},
        *{'test_deepseek_error_consumer_lanes_are_mandatory[' + damage + ']' for damage in ('omit', 'skip', 'duplicate', 'failure')},
        *{'test_extracted_deepseek_capture_requires_complete_rows_and_source[' + damage + ']' for damage in ('missing', 'source-missing', 'source-changed', 'module-missing', 'module-changed', 'config-name', 'config-message', 'error-name', 'error-message', 'failure-message', 'error-code', 'file-message', 'file-failure', 'file-quota', 'file-status', 'settings-model', 'settings-provider', 'settings-retry', 'stream', 'serialization', 'usage', 'request-body', 'accepted', 'origin', 'retry-failure', 'retry-delay', 'retry-policy', 'retry-number', 'retry-split', 'retry-shared', 'retry-form', 'tail', 'duplicate', 'root', 'python', 'executable')},
        *{'test_deepseek_capture_consumer_lanes_are_mandatory[' + damage + ']' for damage in ('omit', 'skip', 'duplicate', 'failure')},
        *{'test_initial_consumer_lanes_are_mandatory[' + damage + ']' for damage in ('omit', 'skip', 'duplicate', 'failure')},
        "test_extracted_ready_requires_source_assets_and_complete_observations[missing]",
        "test_extracted_ready_requires_source_assets_and_complete_observations[source-missing]",
        "test_extracted_ready_requires_source_assets_and_complete_observations[source-changed]",
        "test_extracted_ready_requires_source_assets_and_complete_observations[module-missing]",
        "test_extracted_ready_requires_source_assets_and_complete_observations[module-changed]",
        "test_extracted_ready_requires_source_assets_and_complete_observations[assets-missing]",
        "test_extracted_ready_requires_source_assets_and_complete_observations[asset-changed]",
        "test_extracted_ready_requires_source_assets_and_complete_observations[root]",
        "test_extracted_ready_requires_source_assets_and_complete_observations[python]",
        "test_extracted_ready_requires_source_assets_and_complete_observations[executable]",
        "test_extracted_ready_requires_source_assets_and_complete_observations[tail]",
        "test_extracted_ready_requires_source_assets_and_complete_observations[duplicate]",
        "test_extracted_ready_requires_source_assets_and_complete_observations[outcome]",
        "test_extracted_ready_requires_source_assets_and_complete_observations[late-phase]",
        "test_ready_consumer_lanes_are_mandatory[omit]",
        "test_ready_consumer_lanes_are_mandatory[skip]",
        "test_ready_consumer_lanes_are_mandatory[duplicate]",
        "test_ready_consumer_lanes_are_mandatory[failure]",
        "test_extracted_context_requires_source_identity_and_complete_messages[missing]",
        "test_extracted_context_requires_source_identity_and_complete_messages[source-missing]",
        "test_extracted_context_requires_source_identity_and_complete_messages[source-changed]",
        "test_extracted_context_requires_source_identity_and_complete_messages[module-missing]",
        "test_extracted_context_requires_source_identity_and_complete_messages[module-changed]",
        "test_extracted_context_requires_source_identity_and_complete_messages[root]",
        "test_extracted_context_requires_source_identity_and_complete_messages[python]",
        "test_extracted_context_requires_source_identity_and_complete_messages[executable]",
        "test_extracted_context_requires_source_identity_and_complete_messages[tail]",
        "test_extracted_context_requires_source_identity_and_complete_messages[duplicate]",
        "test_extracted_context_requires_source_identity_and_complete_messages[attribution]",
        "test_extracted_context_requires_source_identity_and_complete_messages[identity-correlation]",
        "test_runtime_context_consumer_lanes_are_mandatory[omit]",
        "test_runtime_context_consumer_lanes_are_mandatory[skip]",
        "test_runtime_context_consumer_lanes_are_mandatory[duplicate]",
        "test_runtime_context_consumer_lanes_are_mandatory[failure]",
        "test_extracted_javascript_requires_fresh_source_modules_assets_and_whole_observations[missing]",
        "test_extracted_javascript_requires_fresh_source_modules_assets_and_whole_observations[source-missing]",
        "test_extracted_javascript_requires_fresh_source_modules_assets_and_whole_observations[source-changed]",
        "test_extracted_javascript_requires_fresh_source_modules_assets_and_whole_observations[module-missing]",
        "test_extracted_javascript_requires_fresh_source_modules_assets_and_whole_observations[module-changed]",
        "test_extracted_javascript_requires_fresh_source_modules_assets_and_whole_observations[assets-missing]",
        "test_extracted_javascript_requires_fresh_source_modules_assets_and_whole_observations[asset-changed]",
        "test_extracted_javascript_requires_fresh_source_modules_assets_and_whole_observations[root]",
        "test_extracted_javascript_requires_fresh_source_modules_assets_and_whole_observations[python]",
        "test_extracted_javascript_requires_fresh_source_modules_assets_and_whole_observations[executable]",
        "test_extracted_javascript_requires_fresh_source_modules_assets_and_whole_observations[tail]",
        "test_extracted_javascript_requires_fresh_source_modules_assets_and_whole_observations[duplicate]",
        "test_extracted_javascript_requires_fresh_source_modules_assets_and_whole_observations[changed]",
        "test_extracted_javascript_requires_fresh_source_modules_assets_and_whole_observations[late-log]",
        "test_javascript_runtime_and_source_consumer_lanes_are_mandatory[omit-test_javascript_runtime]",
        "test_javascript_runtime_and_source_consumer_lanes_are_mandatory[omit-test_javascript_workflow_session]",
        "test_javascript_runtime_and_source_consumer_lanes_are_mandatory[omit-test_javascript_workflow_host]",
        "test_javascript_runtime_and_source_consumer_lanes_are_mandatory[omit-test_javascript_workflow_consumers]",
        "test_javascript_runtime_and_source_consumer_lanes_are_mandatory[skip-test_javascript_runtime]",
        "test_javascript_runtime_and_source_consumer_lanes_are_mandatory[skip-test_javascript_workflow_session]",
        "test_javascript_runtime_and_source_consumer_lanes_are_mandatory[skip-test_javascript_workflow_host]",
        "test_javascript_runtime_and_source_consumer_lanes_are_mandatory[skip-test_javascript_workflow_consumers]",
        "test_javascript_runtime_and_source_consumer_lanes_are_mandatory[duplicate-test_javascript_runtime]",
        "test_javascript_runtime_and_source_consumer_lanes_are_mandatory[duplicate-test_javascript_workflow_session]",
        "test_javascript_runtime_and_source_consumer_lanes_are_mandatory[duplicate-test_javascript_workflow_host]",
        "test_javascript_runtime_and_source_consumer_lanes_are_mandatory[duplicate-test_javascript_workflow_consumers]",
        "test_javascript_runtime_and_source_consumer_lanes_are_mandatory[failure-test_javascript_runtime]",
        "test_javascript_runtime_and_source_consumer_lanes_are_mandatory[failure-test_javascript_workflow_session]",
        "test_javascript_runtime_and_source_consumer_lanes_are_mandatory[failure-test_javascript_workflow_host]",
        "test_javascript_runtime_and_source_consumer_lanes_are_mandatory[failure-test_javascript_workflow_consumers]",
        *{'test_extracted_redirect_requires_fresh_source_and_owned_runtime[' + damage + ']' for damage in (
            'missing', 'source-missing', 'source-changed', 'modules-missing', 'module-changed', 'foreign-root', 'missing-observation')},
    },
    'test_agent_loop_parallel_settings': {
        *{'test_direct_parallel_cap_rejects_invalid_numbers[' + value + ']' for value in ('0', '-1', '1.5', 'True', '2', 'nan', 'inf')},
        *{'test_direct_parallel_cap_resolves_original_default_and_integer_numbers[config' + str(index) + '-' + str(value) + ']'
          for index, value in enumerate((10, 1, 2))},
        'test_parallel_settings_layers_refuses_and_unloads_reversibly',
        *{'test_factory_model_turn_honors_configured_parallel_pool[' + str(value) + ']' for value in (1, 2, 10)},
    },
    'test_tool_scheduler_source': {
        *{'test_actual_source_dispatch_prefix_precedes_later_preparation_and_drains_owned_work[' + implementation + '-' + action + ']'
          for implementation in ('custom-future', 'canonical-body') for action in ('none', 'abort', 'reclassify', 'throw')},
        'test_actual_source_parallel_caps_settings_and_factory_consumers_match',
        'test_actual_source_in_flight_group_keeps_cap_until_exclusive_barrier',
        'test_scheduler_source_order_is_part_of_identity',
        *{'test_scheduler_receipt_refuses_incomplete_or_foreign_observations[' + damage + ']' for damage in (
            'missing-module', 'changed-module', 'empty-closure', 'foreign-root', 'foreign-python', 'missing-row', 'duplicate-row', 'changed-row')},
    },
    'test_upstream_delta': {
        'test_real_readonly_delta_preserves_checkout_and_maps_both_rename_owners_and_consumers',
        'test_nul_parser_preserves_whitespace_unicode_and_both_copy_names',
        *{'test_invalid_git_stream_is_refused[' + name + ']' for name in (
            'M\\x00name', 'R100\\x00old\\x00', 'A\\x00\\x00', 'R101\\x00old\\x00new\\x00',
            'Q\\x00name\\x00', 'M\\x00../outside\\x00', 'M\\x00/absolute\\x00')},
        *{'test_readonly_observer_refuses_changed_or_incomplete_inventory[' + damage + ']'
          for damage in ('dirty', 'wrong-pin', 'hash', 'dependency', 'name', 'missing', 'duplicate')},
        'test_invalid_revision_cannot_become_a_git_option_or_write',
        'test_source_drift_during_observation_is_refused',
        'test_report_output_is_exclusive_and_cannot_change_source_git_or_migration',
        'test_actual_pinned_source_parent_delta_is_readonly_and_source_qualified',
    },
    'test_tool_scheduler_failure_boundaries': {
        'test_ordered_scheduler_finishes_actual_prepared_and_dispatched_results[pre-error-expected0]',
        'test_ordered_scheduler_finishes_actual_prepared_and_dispatched_results[around-error-expected1]',
        'test_ordered_scheduler_finishes_actual_prepared_and_dispatched_results[pre-deny-expected2]',
        'test_ordered_scheduler_finishes_actual_prepared_and_dispatched_results[success-expected3]',
        'test_scheduler_preserves_first_failure_and_drains_without_late_dispatch[False]',
        'test_scheduler_preserves_first_failure_and_drains_without_late_dispatch[True]',
    },
    'test_deepseek_image_journey': {
        'test_extension_request_idle_watchdog_tracks_partial_wire_activity',
        'test_extension_idle_watchdog_does_not_charge_settled_reader_delivery',
    },
    'test_llm_http_cancellation': {
        'test_numeric_ipv4_request_reaches_actual_server_without_dns',
        'test_cancellation_bounds_dns_wait_without_leaving_a_transport',
        'test_stalled_http_times_out_with_typed_failure[headers]',
        'test_stalled_http_times_out_with_typed_failure[body]',
    },
    'test_sdk_stdio_journey': {
        *{'test_sdk_launcher_prompt_notifications_shutdown_and_persistence[' + value + ']' for value in ('False', 'True')},
        *{'test_sdk_launcher_accepts_interleaved_reply_already_observed[' + value + ']' for value in ('False', 'True')},
    },
    'test_sdk_stdio_wait': {
        'test_notifications_cannot_extend_the_response_deadline',
        'test_protocol_failure_is_not_hidden_by_unmatched_frames[frame0]',
        'test_protocol_failure_is_not_hidden_by_unmatched_frames[frame1]',
    },
    'test_sdk_profile_paths': {
        'test_sdk_observer_reads_actual_long_session_path_without_changing_log_identity',
    },
    'test_profile_spine_recovery': {'test_profile_tool_turn_persists_and_resumes_after_shutdown'},
    'test_jsonl_canonical': {
        'test_long_session_paths_preserve_append_cold_read_and_public_location[none]',
        'test_long_session_paths_preserve_append_cold_read_and_public_location[zstd]',
        'test_canonical_registry_uses_lazy_default_checksummed_zstd',
        'test_torn_tail_inspection_is_inert_and_load_commits_repair[zstd]',
        'test_torn_tail_inspection_is_inert_and_load_commits_repair[none]',
        'test_encoding_refusal_preserves_original_artifact',
        'test_jsonl_paths_encode_original_utf16_units',
        'test_cancelled_read_drains_actual_worker_before_return',
        'test_revision_change_retries_actual_file_read',
        'test_append_sync_failure_restores_prefix_or_retains_both_causes[False]',
        'test_append_sync_failure_restores_prefix_or_retains_both_causes[True]',
    },
    'test_jsonl_provider_source': {'test_historical_jsonl_receipt_parser_with_immutable_source_values'},
    'test_jsonl_metadata_boundaries': {
        *{'test_present_null_survives_physical_reads_and_is_refused_at_its_owned_boundary[' + field + '-' + compression + ']'
          for field in ('cwd', 'parentSession', 'seedLength') for compression in ('zstd', 'none')},
        *{'test_nonstring_cwd_preserves_original_project_identity_refusal[' + value + '-' + compression + ']'
          for value in ('False', '1', 'cwd2') for compression in ('zstd', 'none')},
        *{'test_unsupported_format_retains_public_name_and_actual_raw_location[' + version + '-' + compression + ']'
          for version in ('-1', '1', '0.5', '1e999') for compression in ('zstd', 'none')},
    },
    'test_sqlite_canonical': {
        'test_retired_registry_and_product_owned_closed_sql_resources',
        'test_actual_lazy_store_packed_seek_and_detached_revision',
        'test_canonical_plugin_cold_torn_repair_and_unpublished_end_seed',
        'test_existing_page_size_and_revision_survive_reopen',
        'test_current_mutation_ownership_rechecked_before_writing',
        'test_cancelled_waiter_does_not_cancel_shared_open',
        'test_empty_mutations_and_missing_materialization_are_inert',
        'test_busy_journal_retry_reuses_real_handle_and_keeps_security',
        'test_failed_transaction_and_rollback_keep_both_causes',
        *{'test_failed_journal_attempt_preserves_budget_and_retires_real_handle[' + name + ']' for name in (
            'zero-budget', 'non-busy', 'cutoff')},
        *{'test_foreign_layout_refusal_preserves_actual_file_and_closes_handle[' + name + ']' for name in (
            'unversioned', 'old', 'future', 'foreign', 'altered')},
    },
    'test_legacy_session_reader_source': {'test_actual_archived_source_database_reads_exports_and_continues'},
    'test_sqlite_remote': {
        'test_legacy_sqlite_export_remote_model_fork_search_and_cold_restart[minimal]',
        'test_legacy_sqlite_export_remote_model_fork_search_and_cold_restart[standard]',
        'test_legacy_sqlite_export_remote_model_fork_search_and_cold_restart[cordis]',
    },
    'test_sqlite_format': {
        'test_schema_owned_packed_rows_survive_actual_strict_sqlite_and_detached_reads',
        'test_physical_corruption_is_repairable_only_without_a_later_valid_turn_end[False]',
        'test_physical_corruption_is_repairable_only_without_a_later_valid_turn_end[True]',
        'test_packed_output_is_bounded_during_decompression_before_json_parse',
        'test_fatal_utf8_and_bom_match_original_data_column_semantics',
        'test_surface_fields_validate_before_malformed_scalar_data',
        'test_scalar_json_numbers_use_ieee754_and_refuse_non_json_constants',
        'test_provenance_run_expansion_is_bounded_before_allocation',
        'test_zstd_builder_exposes_explicit_staging_inputs',
        'test_hash_pinned_zstd_assets_preserve_exact_git_checkout_bytes',
        *{'test_changed_private_zstd_assets_fail_closed[' + name + ']' for name in (
            'dsh_zstd.dll', 'zstd-dictionary.bin', 'zstd.json', 'build-provenance.json', 'ZSTD-LICENSE', 'LLVM-LICENSE.txt', 'MinGW-COPYING')},
        *{'test_private_decoder_preserves_complete_output_across_buffer_boundaries[' + str(size) + ']' for size in (
            65535, 65536, 65537, 100000, 131072, 200000, 1048576)},
    },
    'test_sqlite_format_source': {'test_actual_schema19_format_source_native_pair',
        'test_complete_sqlite_format_inputs_remain_exact_with_lightweight_inventory'},
    'test_session_tools': {
        'test_optional_plugin_registers_and_reverses_all_five_tools_and_prompt',
        'test_caller_abort_wins_over_late_provider_result_and_drains[False]',
        'test_caller_abort_wins_over_late_provider_result_and_drains[True]',
        'test_preabort_never_invokes_or_logs_provider',
        'test_hostile_error_code_and_logging_fail_closed',
        'test_title_observation_reauthorizes_exact_header_before_exposing_content[caller]',
        'test_title_observation_reauthorizes_exact_header_before_exposing_content[other]',
        'test_deep_lineage_prunes_foreign_subtrees_without_recursion_or_hidden_ids',
        'test_search_deadline_reaches_authorization_and_waits_for_owned_cleanup',
    },
    'test_session_tools_source': {'test_historical_optional_session_tools_retained_native_pair',
        'test_source_inventory_ignores_generated_files_and_cyclic_dependencies'},
    'test_session_tools_profile': {
        'test_optional_profile_model_tools_next_request_and_cold_restart[jsonl]',
        'test_optional_profile_model_tools_next_request_and_cold_restart[jsonl-zstd]',
    },
    "test_session_text": {
        "test_literal_simple_case_equivalents_match_in_both_directions[\\u0412-\\u1c80]",
        "test_literal_simple_case_equivalents_match_in_both_directions[\\ua7cb-\\u0264]",
        "test_literal_simple_case_equivalents_match_in_both_directions[\\U00010d50-\\U00010d70]",
        "test_literal_simple_case_equivalents_match_in_both_directions[\\u1e9e-\\xdf]",
        "test_literal_simple_case_equivalents_match_in_both_directions[s-\\u017f]",
        "test_literal_simple_case_equivalents_match_in_both_directions[k-\\u212a]",
        "test_literal_simple_case_equivalents_match_in_both_directions[\\u0392-\\u03d0]",
        "test_literal_matching_refuses_full_fold_turkic_and_normalization[\\xdf-ss]",
        "test_literal_matching_refuses_full_fold_turkic_and_normalization[\\u0130-i]",
        "test_literal_matching_refuses_full_fold_turkic_and_normalization[\\u0131-I]",
        "test_literal_matching_refuses_full_fold_turkic_and_normalization[\\xe9-e\\u0301]",
        "test_literal_matching_refuses_full_fold_turkic_and_normalization[a-b]",
        "test_literal_unicode_mode_preserves_utf16_scalar_boundaries[\\ud83d\\ude00-\\U0001f600-True]",
        "test_literal_unicode_mode_preserves_utf16_scalar_boundaries[\\U0001f600-\\ud83d\\ude00-True]",
        "test_literal_unicode_mode_preserves_utf16_scalar_boundaries[\\ud83d-\\U0001f600-False]",
        "test_literal_unicode_mode_preserves_utf16_scalar_boundaries[\\ud83d-\\ud83d\\ude00-False]",
        "test_literal_unicode_mode_preserves_utf16_scalar_boundaries[\\ude00-\\U0001f600-False]",
        "test_literal_unicode_mode_preserves_utf16_scalar_boundaries[\\ude00-\\ud83d\\ude00-False]",
        "test_literal_unicode_mode_preserves_utf16_scalar_boundaries[\\ud83d-\\ud83d-True]",
        "test_literal_unicode_mode_preserves_utf16_scalar_boundaries[\\ude00-\\ude00-True]",
        "test_ecmascript_whitespace_is_trimmed_joined_and_refused_when_empty[\\t]",
        "test_ecmascript_whitespace_is_trimmed_joined_and_refused_when_empty[\\n]",
        "test_ecmascript_whitespace_is_trimmed_joined_and_refused_when_empty[\\r]",
        "test_ecmascript_whitespace_is_trimmed_joined_and_refused_when_empty[ ]",
        "test_ecmascript_whitespace_is_trimmed_joined_and_refused_when_empty[\\xa0]",
        "test_ecmascript_whitespace_is_trimmed_joined_and_refused_when_empty[\\u1680]",
        "test_ecmascript_whitespace_is_trimmed_joined_and_refused_when_empty[\\u2000]",
        "test_ecmascript_whitespace_is_trimmed_joined_and_refused_when_empty[\\u200a]",
        "test_ecmascript_whitespace_is_trimmed_joined_and_refused_when_empty[\\u2028]",
        "test_ecmascript_whitespace_is_trimmed_joined_and_refused_when_empty[\\u2029]",
        "test_ecmascript_whitespace_is_trimmed_joined_and_refused_when_empty[\\u202f]",
        "test_ecmascript_whitespace_is_trimmed_joined_and_refused_when_empty[\\u205f]",
        "test_ecmascript_whitespace_is_trimmed_joined_and_refused_when_empty[\\u3000]",
        "test_ecmascript_whitespace_is_trimmed_joined_and_refused_when_empty[\\ufeff]",
        "test_other_python_whitespace_remains_literal_and_semantic[\\x1c]",
        "test_other_python_whitespace_remains_literal_and_semantic[\\x1d]",
        "test_other_python_whitespace_remains_literal_and_semantic[\\x1e]",
        "test_other_python_whitespace_remains_literal_and_semantic[\\x1f]",
        "test_other_python_whitespace_remains_literal_and_semantic[\\x85]",
        "test_other_python_whitespace_remains_literal_and_semantic[\\u180e]",
        "test_other_python_whitespace_remains_literal_and_semantic[\\u200b]",
        "test_other_python_whitespace_remains_literal_and_semantic[\\u2060]",
        "test_literal_regex_operators_and_nul_are_data",
        "test_missing_or_changed_case_folding_data_is_refused[missing]",
        "test_missing_or_changed_case_folding_data_is_refused[changed]",
        "test_corpus_and_lineage_preserve_equal_collation_insertion_order[identities0]",
        "test_corpus_and_lineage_preserve_equal_collation_insertion_order[identities1]",
        "test_canonical_durable_text_filters_repeat_after_context_restart[jsonl]",
        "test_canonical_durable_text_filters_repeat_after_context_restart[sqlite]",
    },
    "test_session_text_source": {
        "test_historical_original_and_retained_native_text_extraction_and_domain_order",
    },
    "test_query_unicode": {
        "test_canonical_and_ignorable_strings_preserve_stable_order[\\xe9-e\\u0301]",
        "test_canonical_and_ignorable_strings_preserve_stable_order[ab-a\\u200bb]",
        "test_canonical_and_ignorable_strings_preserve_stable_order[ab-a\\xadb]",
        "test_canonical_and_ignorable_strings_preserve_stable_order[ab-a\\u2060b]",
        "test_canonical_and_ignorable_strings_preserve_stable_order[a\\u0315\\u0300-\\xe0\\u0315]",
        "test_nullable_fingerprint_preserves_source_case_order",
        "test_equivalent_strings_retain_distinct_request_fingerprints",
        "test_utf16_embedded_nul_and_unpaired_surrogates_are_not_truncated",
        "test_collator_close_is_idempotent_and_refuses_late_comparisons",
        "test_runtime_identity_copies_metadata_and_reports_loaded_files",
        "test_changed_manifest_refused_before_loading[version-value0]",
        "test_changed_manifest_refused_before_loading[version-value1]",
        "test_changed_manifest_refused_before_loading[unicode_version-value2]",
        "test_changed_manifest_refused_before_loading[cldr_version-value3]",
        "test_changed_manifest_refused_before_loading[dll_sha256-value4]",
        "test_changed_manifest_refused_before_loading[license_sha256-value5]",
        "test_missing_runtime_or_license_refused_before_loading[dsh_icudt78.dll]",
        "test_missing_runtime_or_license_refused_before_loading[dsh_icuuc78.dll]",
        "test_missing_runtime_or_license_refused_before_loading[dsh_icuin78.dll]",
        "test_missing_runtime_or_license_refused_before_loading[ICU-LICENSE]",
        "test_missing_runtime_or_license_refused_before_loading[LLVM-LICENSE.txt]",
        "test_corrupt_private_library_refused_before_loading",
        "test_legacy_windows_loader_flags_are_used_for_all_libraries",
        "test_portable_input_verification_does_not_load_libraries",
    },
    "test_query_unicode_source": {
        "test_historical_original_and_retained_native_unicode_and_cursor_observations",
    },
    "test_session_remote": {
        "test_session_remote_create_follow_rename_resume[minimal]",
        "test_session_remote_create_follow_rename_resume[standard]",
        "test_session_remote_create_follow_rename_resume[cordis]",
    },
    "test_query_engine": {
        "test_query_engine_abort_ignoring_source_holds_serialization_until_cleanup[inspect]",
        "test_query_engine_abort_ignoring_source_holds_serialization_until_cleanup[list]",
        "test_query_engine_actual_cordis_publication_readiness_and_retirement[first-search]",
        "test_query_engine_actual_cordis_publication_readiness_and_retirement[never]",
        "test_query_engine_actual_cordis_publication_readiness_and_retirement[startup]",
        "test_query_engine_actual_durable_search_incremental_revision_and_live_preference[jsonl]",
        "test_query_engine_actual_durable_search_incremental_revision_and_live_preference[sqlite]",
        "test_query_engine_actual_live_events_page_rank_owned_request_and_filter_budgets",
        "test_query_engine_close_drains_accepted_source_and_refuses_queued_work",
        "test_query_engine_configuration_refuses_before_context_access[patch0-path must not be blank]",
        "test_query_engine_configuration_refuses_before_context_access[patch1-path must not be blank]",
        "test_query_engine_configuration_refuses_before_context_access[patch2-openAt is not supported]",
        "test_query_engine_configuration_refuses_before_context_access[patch3-defaultLimit must be an integer between 1 and 9007199254740990]",
        "test_query_engine_configuration_refuses_before_context_access[patch4-maxLimit must be an integer between 1 and 9007199254740990]",
        "test_query_engine_configuration_refuses_before_context_access[patch5-snippetChars must be a positive integer]",
        "test_query_engine_configuration_refuses_before_context_access[patch6-readWindowMax must be a non-negative integer]",
        "test_query_engine_configuration_refuses_before_context_access[patch7-persistedInspectConcurrency must be a positive safe integer]",
        "test_query_engine_configuration_refuses_before_context_access[patch8-defaultLimit must be less than or equal to maxLimit]",
        "test_query_engine_configuration_refuses_before_context_access[patch9-journalMode is not supported]",
        "test_query_engine_cursor_rejects_foreign_or_unsafe_offset[-1]",
        "test_query_engine_cursor_rejects_foreign_or_unsafe_offset[1.5]",
        "test_query_engine_cursor_rejects_foreign_or_unsafe_offset[9007199254740992]",
        "test_query_engine_cursor_rejects_foreign_or_unsafe_offset[None]",
        "test_query_engine_cursor_rejects_foreign_or_unsafe_offset[True]",
        "test_query_engine_failed_readiness_is_shared_and_closed_once",
        "test_query_engine_failed_transaction_preserves_both_fts_generations_and_next_search",
        "test_query_engine_optional_provider_child_disposal_waits_for_cleanup",
        "test_query_engine_preabort_disabled_and_invalid_requests_never_open",
        "test_query_engine_readiness_non_error_value_preserves_source_wait_boundary[False]",
        "test_query_engine_readiness_non_error_value_preserves_source_wait_boundary[True]",
        "test_query_engine_shared_readiness_abort_and_close_drain",
    },
    "test_query_engine_source": {
        "test_actual_original_native_query_engine_boundaries",
    },
    "test_sqlite_database": {
        "test_pinned_database_coexists_with_loaded_stdlib_and_enforces_strict_types",
        "test_pinned_database_preserves_bound_storage_values[None]",
        "test_pinned_database_preserves_bound_storage_values[-9223372036854775808]",
        "test_pinned_database_preserves_bound_storage_values[9223372036854775807]",
        "test_pinned_database_preserves_bound_storage_values[1.25]",
        "test_pinned_database_preserves_bound_storage_values[\\u4e2d\\u6587\\x00\\U0001f600]",
        "test_pinned_database_preserves_bound_storage_values[\\x00\\xff]",
        "test_pinned_database_preserves_bound_storage_values[0]",
        "test_pinned_database_preserves_bound_storage_values[1]",
        "test_pinned_database_preserves_bound_storage_values[value8]",
        "test_pinned_database_preserves_bound_storage_values[value9]",
        "test_pinned_database_fts5_unicode61_rank_and_highlight",
        "test_pinned_database_failed_statement_finalizes_and_transaction_rolls_back",
        "test_pinned_database_refuses_unsupported_bindings_without_retaining_statement[True]",
        "test_pinned_database_refuses_unsupported_bindings_without_retaining_statement[9223372036854775808]",
        "test_pinned_database_refuses_unsupported_bindings_without_retaining_statement[value2]",
        "test_pinned_database_refuses_unsupported_bindings_without_retaining_statement[value3]",
        "test_pinned_database_refuses_multi_statement_and_nul_sql_then_retires",
    },
    "test_query_schema": {
        "test_actual_query_schema_keeps_live_tables_local_to_each_connection",
        "test_actual_query_schema_rolls_back_main_and_temporary_fts_as_one_transaction",
        "test_failed_query_schema_initialization_closes_unpublished_real_connection",
        "test_query_schema_refuses_journal_modes_before_file_creation[off]",
        "test_query_schema_refuses_journal_modes_before_file_creation[memory]",
        "test_query_schema_refuses_journal_modes_before_file_creation[wal;DROP TABLE search_state]",
    },
    "test_session_windows_dll_loading": {
        "test_session_dll_loading_uses_unpatched_windows_loader_flags[attributes]",
        "test_session_dll_loading_uses_unpatched_windows_loader_flags[query]",
    },
    "test_query_schema_source": {
        "test_source_query_schema_contract",
    },
    'test_python_directory_mutation': {
        'test_actual_package_publication_waits_for_released_sharing_owner[' + operation + '-' + location + ']'
        for operation in ('add', 'upgrade', 'rollback') for location in ('directory', 'file')
    } | {'test_permanent_directory_holder_preserves_complete_pending_transaction[' + location + ']'
         for location in ('directory', 'file')}
      | {'test_nonsharing_directory_publication_error_is_immediate_and_exact',
         'test_directory_publication_collision_preserves_both_owned_and_foreign_data'},
    'test_gateway_mux_write_lifetime': {
        'test_closed_mux_refuses_item_before_mutating_codec_or_writing[' + value + ']'
        for value in ('False', 'True')
    } | {'test_queued_mux_write_rechecks_physical_close_after_prior_delivery',
         'test_late_stream_item_after_socket_close_drains_without_terminal_or_error_frame',
         'test_terminate_on_closed_transport_finishes_without_close_frame'},
    'test_session_snapshots_source': {'test_source_session_snapshots_contract'},
    'test_session_snapshots': {
        name + '[' + backend + ']' for name in (
            'test_actual_durable_snapshot_revisions_track_owned_batches_and_reopen',
            'test_actual_durable_snapshot_preabort_has_exact_reason_without_listing')
        for backend in ('jsonl', 'sqlite')
    } | {
        'test_jsonl_snapshot_stat_failure_and_abort_priority[' + pair + ']'
        for pair in ('False-False', 'True-False', 'False-True', 'True-True')
    } | {'test_sqlite_revision_upgrade_preserves_existing_header_and_incarnation',
         'test_failed_sqlite_revision_upgrade_rolls_back_ddl_and_backfill',
         'test_failed_sqlite_event_batch_rolls_back_revision_with_event_suffix',
         'test_windows_file_revision_handles_are_closed_after_success_and_stat_failure',
         'test_two_sqlite_instances_observe_same_namespace_and_atomic_revision',
         'test_windows_file_revision_supports_long_unicode_paths_without_os_patches'},
    'test_webserver_peer_reset': {
        'test_owned_socket_contains_only_windows_peer_reset_at_shutdown[' + value + ']'
        for value in ('10054', '10053', 'None')
    } | {'test_reset_during_actual_proactor_cleanup_closes_socket_and_notifies_once',
         'test_owned_listener_cancellation_releases_accept_and_bound_port'} | {
        'test_real_peer_resets_retire_owned_connections_and_leave_host_healthy[' + value + ']'
        for value in ('False', 'True')},
    'test_session_requests_source': {'test_source_session_requests_contract'},
    'test_session_sqlite_query_source': {'test_unchanged_original_sqlite_query_specs'},
    'test_session_requests': {
        name + '[' + backend + ']' for name in (
            'test_actual_durable_search_request_captures_query_before_await',
            'test_actual_durable_invalid_search_precedes_abort_and_index_access')
        for backend in ('jsonl', 'sqlite')},
    'test_session_filters_source': {'test_source_session_filters_contract'},
    'test_session_filters': {
        name + '[' + backend + ']' for name in (
            'test_actual_durable_filters_hold_inputs_before_await_and_classify_surface',
            'test_actual_durable_filter_pre_abort_and_invalid_bounds_do_not_access_backend')
        for backend in ('jsonl', 'sqlite')},
    'test_session_lineage_source': {'test_source_session_lineage_contract'},
    'test_session_event_trace_source': {'test_retained_event_trace_against_immutable_old_source'},
    'test_session_lineage': {
        name + '[' + backend + ']' for name in (
            'test_actual_durable_lineage_is_cold_ordered_and_marks_unresolved_parent',
            'test_actual_durable_lineage_pre_abort_uses_exact_reason_without_backend_access')
        for backend in ('jsonl', 'sqlite')},
    'test_session_event_trace': {
        'test_actual_durable_surface_event_trace_and_window_stay_cold_and_detached[' + backend + ']'
        for backend in ('jsonl', 'sqlite')},
    'test_session_corpus_read_source': {'test_actual_original_and_native_corpus_load_and_title_batch_signal_drain_and_source_ownership'},
    'test_session_corpus_read': {
        name + '[' + backend + ']' for name in (
            'test_actual_durable_corpus_load_and_title_batch_are_cold_detached_and_immutable',
            'test_actual_durable_title_batch_pre_abort_preserves_reason_without_listing')
        for backend in ('jsonl', 'sqlite')},
    'test_python_plugin_zip_staging': {
        'test_wrapped_zip_needs_no_post_extraction_subroot_rename[' + operation + ']'
        for operation in ('add', 'upgrade')},
    'test_session_corpus_list_source': {'test_actual_original_and_native_corpus_list_errors_signals_and_source_ownership'},
    'test_session_corpus_list': {
        name + '[' + backend + ']' for name in (
            'test_actual_durable_list_refuses_exact_pre_abort_before_backend_access',
            'test_actual_durable_list_keeps_live_precedence_and_detaches_returned_headers')
        for backend in ('jsonl', 'sqlite')},
    'test_session_observation_read_source': {'test_actual_original_and_native_point_read_failures_and_retained_cut_ownership'},
    'test_projection_cache_failure_source': {'test_historical_original_and_retained_native_cache_failures'},
    'test_subagent_acp_peer_encoding': {'test_acp_peer_reads_utf8_wire_without_inherited_python_encoding'},
    'test_subprocess_tree_source': {'test_actual_original_and_native_physical_windows_tree_lifecycle'},
    'test_subprocess_physical_tree': {'test_actual_owned_root_and_descendant_exit[' + name + ']' for name in ('direct', 'dispose', 'abort', 'terminate')},
    'test_subprocess_ownership_source': {'test_actual_original_subprocess_service_pending_exit_and_teardown_failure_ownership'},
    'test_mcp_disposal_source': {'test_historical_mcp_disposal_native_queue_and_factory_ownership'},
    'test_subagent_acp_teardown_source': {'test_actual_original_subprocess_acp_teardown_failure_aggregate_causes_and_identity'},
    'test_subagent_acp_dispose_cancellation': {
        'test_cancelled_dispose_awaiter_cannot_cancel_owned_eof_flush_and_process_reap',
        'test_cancelled_start_awaiter_reaps_unpublished_blocked_new_session_child'},
    'test_subagent_acp_source': {'test_actual_original_acp_subagent_runs_match_native_complete_public_observations'},
    'test_agent_signal_source': {'test_actual_original_model_tool_signal_generation_and_cancelled_admission_recover'},
    'test_subagent_acp_process': {'test_actual_parent_acp_subprocess_child_file_model_chain_and_reap'},
    'test_subagent_acp_signal': {'test_actual_agent_model_tool_signal_preserves_abort_reason_and_next_turn_generation'},
    'test_subagent_acp_consumer': {
        'test_canonical_profile_actual_tools_consumer_owns_acp_child_exit[' + backend + ']'
        for backend in ('jsonl', 'jsonl-zstd')
    },
    'test_subagent_acp': {
        'test_real_acp_child_output_protocol_and_terminal_reason[' + reason + '-' + expected + ']'
        for reason, expected in (('end_turn', 'completed'), ('max_tokens', 'max-tokens'),
            ('refusal', 'refusal'), ('cancelled', 'aborted'), ('max_turn_requests', 'error'))
    } | {
        'test_actual_permission_decision_is_safe_and_first_allow_selected[' + policy + '-' + no_allow + '-' + expected + ']'
        for policy, no_allow, expected in (('reject', 'False', 'denied'),
            ('allow', 'False', 'allowed'), ('allow', 'True', 'denied'))
    } | {'test_noncooperative_cancel_settles_partial_result_then_dispose_proves_exit',
         'test_eof_flush_and_explicit_credentials_use_owned_subprocess_seam',
         'test_startup_abort_rolls_back_unpublished_real_child',
         'test_safe_configuration_and_spawn_failure_do_not_leak_path',
         'test_provider_registration_is_reversible_and_rejects_parent_capabilities'},
    'test_acp_mcp_source': {'test_actual_acp_source_mcp_declarations_defaults_errors_and_prevalidation'},
    'test_acp_mcp_runtime_source': {'test_actual_source_and_native_acp_session_mcp_consumer_lifecycle'},
    'test_acp_mcp_abort_source': {'test_actual_source_and_native_mcp_startup_abort_wait_for_late_handshake_then_reap'},
    'test_acp_mcp_process': {'test_actual_acp_process_owns_stdio_http_session_tools_and_model_consumers'},
    'test_acp_mcp_runtime': {
        'test_actual_profile_session_mcp_tools_are_isolated_reaped_and_remounted[' + backend + ']'
        for backend in ('jsonl', 'jsonl-zstd')
    } | {'test_actual_profile_http_mcp_headers_and_tool_consumer_are_session_owned'} | {
        'test_actual_factory_rolls_back_all_mcp_children_before_agent_publication[' + failure + ']'
        for failure in ('invalid-declaration', 'missing-executable')
    } | {
        'test_cancelled_unpublished_mcp_setup_drains_real_child[' + reason + ']'
        for reason in ('request-abort', 'bridge-close')
    },
    'test_mcp_http_source': {'test_historical_source_http_sdk_wire_results_errors_and_close'},
    'test_mcp_supervisor_source': {'test_sealed_legacy_supervisor_with_current_helpers_and_retained_consumer'},
    'test_mcp_factory_source': {'test_retained_sdk_factory_failure_keeps_close_barrier_without_retry'},
    'test_mcp_http_transport': {
        'test_actual_http_json_sse_and_explicit_session_termination[' + mode + ']'
        for mode in ('json', 'json-batch', 'json-bom', 'post-sse', 'sse-bom', 'get-sse', 'session', 'delete-405')
    } | {
        'test_actual_http_failure_cannot_invent_success[' + mode + ']'
        for mode in ('status-401', 'unexpected-content', 'missing-content', 'peer-error')
    } | {
        'test_actual_http_pending_cancel_timeout_and_close_reclaim_resources[' + mode + ']'
        for mode in ('cancel', 'timeout', 'close-pending')
    } | {'test_actual_http_plugin_activation_tools_consumer_and_scope_unload'},
    'test_mcp_schema': {'test_pinned_mcp_schemas_preserve_all_raw_source_parse_observations'},
    'test_mcp_config': {'test_actual_source_configuration_defaults_errors_and_raw_reconnect_resolution'},
    'test_mcp_tools_source': {'test_sealed_legacy_bridge_module_with_current_helpers_and_retained_consumer'},
    'test_mcp_image_consumer': {'test_real_stdio_image_tool_finalizes_durable_refs_and_cold_model_request'},
    'test_mcp_stdio_transport': {
        'test_actual_handshake_tools_correlation_notifications_and_scrubbed_environment',
        'test_invalid_negotiation_closes_actual_process_before_exposing_client',
    } | {
        'test_spawn_is_owned_before_await_and_late_process_is_reaped[' + reason + ']'
        for reason in ('dispose', 'cancel-connect')
    } | {
        'test_owned_pending_request_settles_and_late_work_cannot_survive_shutdown[' + reason + ']'
        for reason in ('close', 'cancel', 'timeout')
    },
    'test_mcp_supervisor': {'test_real_stdio_connection_registers_actual_tools_service_consumer'},
    'test_acp_permission_process': {
        'test_actual_permission_process_keeps_one_shot_tool_and_shutdown_ownership[' + mode + ']'
        for mode in ('allow', 'reject', 'malformed', 'cancel-late', 'close-late', 'eof')
    },
    'test_acp_stdio_journey': {
        'test_actual_acp_profile_stdio_output_and_new_process_durable_resume',
        'test_real_process_concurrent_sessions_cancel_only_owned_request[session/cancel]',
        'test_real_process_concurrent_sessions_cancel_only_owned_request[$/cancel_request]',
        'test_real_process_eof_cancels_active_turn_and_reopens_durable_session',
    },
    'test_browser_compat': {
        'test_host_owns_early_injection_and_unload_removes_it',
        'test_independent_realm_capabilities_and_native_preservation',
        'test_real_browser_journey_observer_has_valid_module_syntax[web_journey_browser.mjs]',
        'test_real_browser_journey_observer_has_valid_module_syntax[rc3_document_journey.mjs]',
        'test_real_browser_journey_observer_has_valid_module_syntax[rc3_application_journey.mjs]',
    },
    'test_color_mix_gate': {
        *{'test_captured_original_browser_css_lifetimes[' + browser + ']'
          for browser in ('native108', 'modern')},
        *{'test_css_qualification_refuses_incomplete_or_changed_observations[' + damage + '-' + browser + ']'
          for damage in ('missing', 'paint', 'theme', 'original', 'listener', 'media', 'retained-inline',
                         'parser', 'native-invasion', 'prior-owner') for browser in ('native108', 'modern')},
    },
    'test_browser108_gate': {
        'test_zip_bound_browser_uses_runtime_composed_adapter_and_rejects_fragment',
        'test_all_fixed_observer_resources_are_required',
        *{'test_profile_reference_and_history_require_actual_observations[' + damage + ']'
          for damage in ('reference-candidates', 'reference-chip', 'reference-body', 'history-count',
                         'history-unloaded', 'history-tail', 'history-loaded', 'history-prompt',
                         'history-offscreen', 'history-untrusted', 'history-focus', 'history-cold')},
        'test_profile_imports_remain_bound_to_zip_after_owned_extraction_cleanup',
        *{'test_warm_lane_requires_successful_fresh_observation_and_unchanged_acknowledgement[' + damage + ']'
          for damage in ('none', 'missing-prior', 'failed-prior', 'prior-not-fresh', 'prior-bytes',
                         'notice-version', 'durable-version', 'settings-before', 'settings-after',
                         'notice-visible', 'notice-reappeared', 'host-identity', 'settings-path', 'missing-proof', 'wrong-step',
                         'prior-path', 'prior-raw-hash', 'raw-prior-removed', 'self-consistent-prior')},
        *{'test_notice_caller_rejects_changed_raw_input_before_launch[' + damage + ']'
          for damage in ('raw-prior', 'raw-settings', 'malformed-settings')},
        *{'test_profile_journeys_require_all_lanes_and_owned_runtime[' + damage + ']'
          for damage in ('lane', 'phase', 'scenario', 'result', 'cancel', 'root', 'python',
                         'interpreter', 'exit', 'module', 'bytes', 'version', 'late', 'zip', 'console',
                         'plan-panel', 'plan-result', 'plan-link', 'plan-order', 'plan-cold',
                         'plan-event-order', 'plan-mode-type')},
        *{'test_zip_bound_observer_rejects_damage_after_valid_baseline[' + damage + ']'
          for damage in ('absent', 'version', 'revision', 'binary', 'ua', 'adapter', 'zip',
                         'exception', 'console', 'late', 'already-patched', 'timeout', 'host', 'missing-step')},
    },
    'test_cordis_observer_startup': {
        'test_isolated_observer_executes_complete_source_journeys[runner]',
        'test_isolated_observer_executes_complete_source_journeys[retirement]',
    },
    'test_tools_thrown_values': {
        'test_tool_body_cancel_preserves_original_reason',
        *{'test_actual_tool_body_public_error[value-' + str(index) + ']' for index in range(16)},
        *{'test_actual_tool_body_public_error[' + name + ']' for name in (
            'cycle-array', 'bad-string', 'getter-throws', 'error-number-message', 'typed-error',
            'foreign-coded-error', 'getter-attribute-error', 'fs', 'goal', 'subagent', 'llm', 'attachment')},
    },
    'test_pwsh_output_encoding': {
        'test_truncated_fatal_stderr_remembers_encoding_and_preserves_complete_raw_log[]',
        'test_truncated_fatal_stderr_remembers_encoding_and_preserves_complete_raw_log[\\xff\\xfe]',
        'test_real_redirected_child_preserves_fatal_stderr_and_exit_status',
        'test_generic_subprocess_utf8_contract_is_unchanged',
        'test_unconfirmed_codepage_is_escaped_without_guessing_gbk',
    },
    'test_python_plugin_atomic_file': {
        'test_atomic_install_commit_waits_for_real_non_delete_reader',
        'test_terminal_commit_error_preserves_first_outcome_and_original_bytes',
        'test_unrelated_commit_failure_is_not_retried',
    },
    'test_portable_vendor_identities': {
        'test_missing_identity_refuses_but_pinned_bundle_resolves',
        *{'test_invalid_vendor_closure_refused_before_publication[' + damage + ']'
          for damage in ('missing-license', 'empty-version', 'duplicate-name')},
    },
    'test_engine_composition_consumers': {
        'test_complete_actual_compositions',
        *{'test_real_composition_consumer_rejects_changed_values[' + damage + ']'
          for damage in ('model', 'request-presence', 'request-order', 'event-order', 'unknown-child',
                         'disposed', 'cancel', 'ralph-result')},
    },
    'test_native_web_browser': {
        'test_browser_extension_isolation_preserves_application_error_observation',
        'test_original_browser_native_host_cordis_lifecycle[lifecycle]',
        'test_original_browser_native_host_cordis_lifecycle[inspect]',
        'test_original_browser_native_host_cordis_lifecycle[inventory-layout-boundary]',
    },
    'test_python_plugin_versions': {
        'test_long_plugin_tree_preserves_hashes_and_rejects_current_damage[bytes]',
        'test_long_plugin_tree_preserves_hashes_and_rejects_current_damage[junction]',
    },
    'test_python_web_plugin': {'test_original_browser_installed_python_web_package_journey'},
    'test_python_client_build': {
        'test_original_browser_built_creative_source_restart_upgrade_rollback[host]',
        'test_original_browser_built_creative_source_restart_upgrade_rollback[session]',
    },
    'test_portable_smoke': {
        'test_smoke_dist_portable_directory[' + profile + ']'
        for profile in ('minimal', 'standard', 'creative', 'web', 'headless')
    },
}

REQUIRED_REGRESSION['test_current_release_gate'].update({
    'test_extracted_rc1_capabilities_require_exact_source_and_candidate[' + damage + ']'
    for damage in ('missing', 'source', 'input', 'root', 'python', 'modules', 'case', 'outcome')
})
REQUIRED_REGRESSION['test_storage_atomic_replace'] = {
    *{'test_windows_transient_replace_preserves_durable_temporary_file[' + str(code) + ']'
      for code in (5, 32, 33)},
    'test_replace_failure_is_bounded_and_keeps_original_record[5-6]',
    'test_replace_failure_is_bounded_and_keeps_original_record[112-1]',
}
REQUIRED_REGRESSION['test_current_release_orchestration'] = {
    'test_current_cli_routes_to_current_qualification',
    'test_current_x86_runtime_freezes_separate_approved_dependencies',
    'test_current_archives_cannot_substitute_the_other_architecture',
    *{'test_current_desktop_requires_owned_candidate_and_complete_real_observations[' + damage + ']'
      for damage in ('none', 'candidate', 'dirty', 'partial-pipe', 'installer-bytes',
                     'browser-rejected', 'browser-error', 'browser-console')},
}
REQUIRED_REGRESSION['test_desktop_input_scope'] = {
    'test_desktop_current_frontend_keeps_explicit_historical_shell_origin',
    *{'test_desktop_rejects_stale_current_inputs_and_relabelled_shell[' + damage + ']'
      for damage in ('target', 'protocol', 'source-bytes', 'frontend', 'origin-bytes',
                     'origin-label', 'carrier', 'retained-bytes')},
}
REQUIRED_REGRESSION['test_message_feedback_contract'] = {
    'test_durable_feedback_identity_accepts_whole_json_numbers',
    *{'test_durable_feedback_identity_rejects_non_safe_integer_numbers[' + value + ']'
      for value in ('True', '1.5', '-1', 'nan', 'inf', '9007199254740992')},
}
REQUIRED_REGRESSION['test_message_feedback_loader_composition'] = {
    'test_persists_a_checkpointed_target_and_its_sidecar_across_a_cold_restart',
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*arguments, root=None):
    return subprocess.check_output(['git', '-C', str(root or ROOT)] + list(arguments),
                                   encoding='utf-8').strip()


def source_snapshot():
    names = subprocess.check_output(
        ['git', '-C', str(ROOT), 'ls-files', '--cached', '--others', '--exclude-standard', '-z'],
        encoding='utf-8').split('\0')
    return {name: digest(ROOT / name) for name in sorted(set(names))
            if name and (ROOT / name).is_file()}


def release_environment(browser):
    environment = {name: value for name, value in os.environ.items()
                   if not re.search(r'(?:^|_)(?:API_KEY|API_TOKEN|ACCESS_TOKEN|REFRESH_TOKEN|OAUTH_TOKEN)$', name, re.I)
                   and name.upper() not in ('DSH_HOME', 'PYTHONPATH', 'PYTHONHOME')}
    environment['DSH_TEST_CHROMIUM'] = str(browser)
    return environment


def run(command, name, output, accepted=(0,), env=None, timeout=600, cwd=None):
    print(name, flush=True)
    with (output / (name + '.log')).open('w', encoding='utf-8') as stream:
        process = subprocess.Popen(command, cwd=str(cwd or ROOT), stdout=stream,
                                   stderr=subprocess.STDOUT, env=env, start_new_session=os.name != 'nt')
        try:
            return_code = process.wait(timeout=timeout)
        except BaseException as failure:
            cleanup = dict(root_pid=process.pid, primary_failure=type(failure).__name__)
            try:
                if process.poll() is None:
                    if os.name == 'nt':
                        stopped = subprocess.run(['taskkill.exe', '/PID', str(process.pid), '/T', '/F'],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30)
                        cleanup.update(tree_exit_code=stopped.returncode, tree_output_hex=stopped.stdout.hex())
                        if stopped.returncode != 0 and process.poll() is None:
                            raise RuntimeError('Owned release process tree did not stop')
                    else:
                        os.killpg(process.pid, signal.SIGKILL)
            except Exception as cleanup_failure:
                cleanup['cleanup_failure'] = dict(name=type(cleanup_failure).__name__, message=str(cleanup_failure))
            finally:
                if process.poll() is None:
                    process.kill()
                process.wait()
                cleanup['root_exit_code'] = process.returncode
                try:
                    (output / (name + '-cleanup.json')).write_text(json.dumps(cleanup, indent=2) + '\n', encoding='utf-8')
                except OSError as audit_failure:
                    failure.cleanup_audit_failure = str(audit_failure)
            raise
    if return_code not in accepted:
        raise RuntimeError('%s failed (%d); see %s' % (name, return_code, output / (name + '.log')))
    return return_code


def run_browser_compatibility_semantics(node, source, browser108, browser, output, environment):
    destination = output / 'browser-compatibility-semantics'
    run([str(node), str(ROOT / 'scripts/browser_anchor_semantics.mjs'), str(source),
         str(destination), str(browser108), str(browser)],
        destination.name, output, env=environment, timeout=180)
    observations = destination / 'observations.json'
    report = json.loads(observations.read_text(encoding='utf-8'))
    if report.get('passed') is not True or report.get('errors'):
        raise RuntimeError('Browser compatibility semantics did not pass')
    return dict(status='passed', rows=len(report['rows']), observations_sha256=digest(observations))


def prepare_node_dependencies(output, environment):
    npm = shutil.which('npm.cmd')
    if not npm:
        raise RuntimeError('pinned npm must be on PATH for the development oracle')
    for folder in ('scripts/oracles', 'scripts/oracles/official', 'scripts/source-runtime'):
        run([npm, 'ci', '--legacy-peer-deps', '--no-audit', '--no-fund'],
            'node-' + Path(folder).name, output, env=environment, timeout=1200, cwd=ROOT / folder)
    run([str(ROOT / '.venv/Scripts/python.exe'), 'scripts/prepare_reference.py', '--output',
         str(output / 'reference-preparation')], 'reference-preparation', output,
        env=environment, timeout=3600)


def validate_regression_collection(rows):
    """Check actual collected identities, without treating collection as execution."""
    required = {(module, name) for module, names in REQUIRED_REGRESSION.items() for name in names}
    observed = set()
    for row in rows:
        classname, name = row['classname'], row['name']
        segments = classname.split('.')
        matches = [(".".join(segments[position:]), name) for position in range(len(segments))
                   if (".".join(segments[position:]), name) in required]
        if len(matches) > 1:
            raise RuntimeError('Collected regression lane identity is ambiguous: ' + classname + '.' + name)
        if matches:
            key = matches[0]
            if key in observed:
                raise RuntimeError('Required regression lane collected more than once: ' + str(key))
            observed.add(key)
    if observed != required:
        raise RuntimeError('Required regression lanes not collected: ' + str(sorted(required - observed)))
    return dict(required_lanes=len(observed), collected=len(rows))


def validate_regression(path):
    suites = ET.parse(str(path)).getroot()
    required = {(module, name) for module, names in REQUIRED_REGRESSION.items() for name in names}
    observed = set()
    for case in suites.iter('testcase'):
        classname, name = case.get('classname', ''), case.get('name')
        segments = classname.split('.')
        matches = [(".".join(segments[position:]), name) for position in range(len(segments))
                   if (".".join(segments[position:]), name) in required]
        if len(matches) > 1:
            raise RuntimeError('Regression lane identity is ambiguous: ' + classname + '.' + str(name))
        key = matches[0] if matches else (classname.split('.')[-1], name)
        if case.find('failure') is not None or case.find('error') is not None:
            raise RuntimeError('Regression contains a failure: ' + str(key))
        if key in required:
            if key in observed or case.find('skipped') is not None:
                raise RuntimeError('Required browser/Portable lane did not execute once: ' + str(key))
            observed.add(key)
    if observed != required:
        raise RuntimeError('Required browser/Portable lanes missing: ' + str(sorted(required - observed)))
    return {'required_lanes': len(observed),
            'skipped': sum(case.find('skipped') is not None for case in suites.iter('testcase'))}


def validate_paired(path):
    report = json.loads(path.read_text(encoding='utf-8'))
    if 'cases' in report and not report['cases']:
        raise RuntimeError('Paired gate has no observed cases: ' + str(path))
    if report.get('mismatches') or report.get('passed') is False or report.get('status') in ('failed', 'different'):
        raise RuntimeError('Paired gate contains a failure: ' + str(path))
    if report.get('status') in ('matched', 'passed') or report.get('passed') is True:
        return report
    if (type(report.get('cases')) is int and report['cases'] > 0
            and report.get('matched') == report['cases'] and report.get('mismatches') == []):
        return report
    raise RuntimeError('Paired gate has no successful receipt: ' + str(path))


def validate_office_acceptance(report, candidate):
    office = candidate.get('office_runtime_input')
    if (not isinstance(office, dict) or report.get('provenance', {}).get('office_runtime_input') != office
            or report.get('officeRuntimeInput') != office):
        raise RuntimeError('Extracted pinned offline Office runtime acceptance differs')
    return office


def validate_extracted(path, archive, candidate):
    report = json.loads(path.read_text(encoding='utf-8'))
    return validate_extracted_value(report, path, archive, candidate)


def validate_extracted_value(report, path, archive, candidate):
    """Validate decoded receipt values; file loading stays at the public boundary."""
    validate_office_acceptance(report, candidate)
    ucrt = candidate.get('ucrt_input')
    if (not isinstance(ucrt, dict) or report.get('provenance', {}).get('ucrt_input') != ucrt
            or report.get('ucrtInput') != ucrt):
        raise RuntimeError('Extracted pinned app-local UCRT acceptance differs')
    frontend = candidate.get('frontend')
    if (not isinstance(frontend, dict) or report.get('provenance', {}).get('frontend') != frontend
            or report.get('frontendFilesChecked') != len(frontend['files'])
            or report.get('frontendClientFilesChecked') != len(frontend['client_files'])
            or report.get('frontendBuildDigest') != frontend['build_record']['artifacts']['sha256']):
        raise RuntimeError('Extracted complete frontend build acceptance differs')
    if (report.get('result') != 'passed' or report.get('browser', {}).get('passed') is not True
            or not report.get('runtime') or report.get('runtimeStderr')
            or report.get('acp', {}).get('processes') != 2
            or report.get('acp', {}).get('steps') != ['initialize-0', 'invalid-params-before-effects',
                'persistent-new', 'close-list-0', 'eof-0', 'initialize-1',
                'new-process-resume-no-history-updates', 'close-list-1', 'eof-1']
            or report.get('acpPermissions', {}).get('processes') != 6
            or report.get('acpPermissions', {}).get('modes') != ['allow', 'reject', 'malformed', 'cancel-late', 'close-late', 'eof']
            or len(report.get('acpPermissions', {}).get('observations', [])) != 6
            or report.get('frontendFilesChecked', 0) <= 0):
        raise RuntimeError('Extracted runtime/browser/ACP acceptance is incomplete')
    from scripts.ripgrep_runtime_gate import validate_runtime as validate_native_search
    try:
        validate_native_search(report.get('nativeSearch'), Path(report['mcpStdio']['root']),
            Path(report['mcpStdio']['root']) / 'python.exe', candidate['native_search_modules'],
            Path(report['mcpStdio']['root']).parent / 'native-search-workspace', check_files=False)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted native search acceptance is incomplete') from error
    if candidate.get('browserCompatibility'):
        from scripts.browser108_gate import validate_observation, validate_profile_journeys
        identity = candidate['browserCompatibility']
        validate_observation(report.get('browser108', {}), archive, identity['adapter_sha256'],
            report.get('browser108NoticeInput'), report.get('browser'), path.with_suffix('.browser.json'))
        if report.get('browser108InputSha256') != identity['input_sha256']:
            raise RuntimeError('Extracted Chromium 108 input differs from frozen candidate')
        validate_profile_journeys(report.get('browser108ProfileJourneys'), archive,
            identity['adapter_sha256'], Path(report['runtime']['identity']['executable']).parent, check_files=False)
    for row, mode in zip(report['acpPermissions']['observations'], report['acpPermissions']['modes']):
        expected = {'allow': 'allowed-once', 'reject': 'rejected', 'malformed': 'unavailable'}.get(mode, 'cancelled')
        audit = row.get('audit', [])
        if (row.get('mode') != mode or row.get('executed') is not (mode == 'allow') or row.get('stderr') != ['']
                or row.get('modelRequests') != (2 if mode in ('allow', 'reject', 'malformed') else 1)
                or [event.get('type') for event in audit] != ['approval/asked', 'approval/decided']
                or audit[0]['data'].get('id') != audit[1]['data'].get('id')
                or audit[1]['data'].get('outcome') != expected):
            raise RuntimeError('Extracted permission ownership/audit observations are incomplete')
    mcp = report.get('mcpStdio', {})
    try:
        validate_mcp_runtime(mcp)
    except ValueError as error:
        raise RuntimeError('Extracted MCP stdio observations are incomplete') from error
    try:
        validate_mcp_http_runtime(report.get('mcpHttp', {}))
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted MCP HTTP observations are incomplete') from error
    try:
        validate_acp_mcp_process(report.get('acpMcp'))
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted ACP MCP process observations are incomplete') from error
    try:
        validate_subagent_acp_process(report.get('subagentAcp'))
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted subprocess ACP file/model observations are incomplete') from error
    try:
        validate_subagent_acp_teardown(report.get('subagentAcpTeardown'))
        if report['subagentAcpTeardown']['root'] != report['mcpStdio']['root']:
            raise ValueError('Subprocess ACP teardown came from a different runtime')
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted subprocess ACP teardown observations are incomplete') from error
    try:
        validate_mcp_disposal(report.get('mcpDisposal'))
        if report['mcpDisposal']['root'] != report['mcpStdio']['root']:
            raise ValueError('MCP disposal came from a different runtime')
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted MCP disposal observations are incomplete') from error
    try:
        validate_subprocess_ownership(report.get('subprocessOwnership'))
        if report['subprocessOwnership']['root'] != report['mcpStdio']['root']:
            raise ValueError('Subprocess ownership came from a different runtime')
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted subprocess ownership observations are incomplete') from error
    try:
        validate_subprocess_tree(report.get('subprocessTree'), Path(report['mcpStdio']['root']))
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted physical subprocess tree observations are incomplete') from error
    try:
        validate_projection_cache_reads(report.get('projectionCacheReads'))
        if report['projectionCacheReads']['root'] != report['mcpStdio']['root']:
            raise ValueError('Projection cache reads came from a different runtime')
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted projection cache read observations are incomplete') from error
    try:
        validate_session_observation_reads(report.get('sessionObservationReads'))
        if report['sessionObservationReads']['root'] != report['mcpStdio']['root']:
            raise ValueError('Session observation reads came from a different runtime')
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted Session observation read observations are incomplete') from error
    try:
        validate_session_corpus_list(report.get('sessionCorpusList'))
        if report['sessionCorpusList']['root'] != report['mcpStdio']['root']:
            raise ValueError('Session corpus listing came from a different runtime')
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted Session corpus listing observations are incomplete') from error
    try:
        validate_session_corpus_read(report.get('sessionCorpusRead'))
        if report['sessionCorpusRead']['root'] != report['mcpStdio']['root']:
            raise ValueError('Session corpus reads came from a different runtime')
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted Session corpus read observations are incomplete') from error
    try:
        if not isinstance(candidate['query_unicode_observations_sha256'], str) or not isinstance(candidate['query_unicode_locale'], str):
            raise ValueError('Unicode source identity is missing')
        validate_query_unicode(report.get('queryUnicode'), report['mcpStdio']['root'],
                               candidate['query_unicode_observations_sha256'], candidate['query_unicode_locale'])
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted queryUnicode observations are incomplete') from error
    try:
        if not isinstance(candidate['session_text_observations_sha256'], str) or not isinstance(candidate['session_text_locale'], str):
            raise ValueError('Session text source identity is missing')
        validate_session_text(report.get('sessionText'), report['mcpStdio']['root'],
                              candidate['session_text_observations_sha256'], candidate['session_text_locale'])
        input_digest = candidate['session_text_inputs_sha256']
        if not isinstance(input_digest, str) or not re.fullmatch(r'[0-9a-f]{64}', input_digest) or report.get('sessionTextInputSha256') != input_digest:
            raise ValueError('Session text input receipt differs')
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted sessionText observations are incomplete') from error
    try:
        if not isinstance(candidate['session_tools_observations_sha256'], str) or not isinstance(candidate['session_tools_modules'], dict):
            raise ValueError('Session tool source digest is missing')
        validate_session_tools(report.get('sessionTools'), report['mcpStdio']['root'],
                               candidate['session_tools_observations_sha256'], candidate['session_tools_modules'])
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted sessionTools observations are incomplete') from error
    try:
        required = ('sqlite_format_observations_sha256', 'sqlite_format_frames_sha256', 'sqlite_format_inputs_sha256')
        if any(not isinstance(candidate[name], str) or not re.fullmatch('[0-9a-f]{64}', candidate[name]) for name in required):
            raise ValueError('SQLite format Source identity is missing')
        if not isinstance(candidate['sqlite_format_modules'], dict) or not isinstance(candidate['sqlite_format_assets'], dict):
            raise ValueError('SQLite format file closure is missing')
        validate_sqlite_format(report.get('sqliteFormat'), report['mcpStdio']['root'],
                              candidate['sqlite_format_observations_sha256'], candidate['sqlite_format_frames_sha256'],
                              candidate['sqlite_format_modules'], candidate['sqlite_format_assets'])
        if report.get('sqliteFormatInputSha256') != candidate['sqlite_format_inputs_sha256']:
            raise ValueError('SQLite format generated inputs differ')
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted sqliteFormat observations are incomplete') from error
    try:
        validate_rc1_capabilities(report.get('rc1Capabilities'), report['mcpStdio']['root'],
            candidate['rc1_observations_sha256'], candidate['rc1_inputs_sha256'], candidate['rc1_modules'])
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted rc1Capabilities observations are incomplete') from error
    try:
        modules = candidate['legacy_reader_modules']
        if not isinstance(modules, dict) or not modules:
            raise ValueError('Legacy reader file closure is missing')
        validate_legacy_reader(report.get('legacySessionReader'), report['mcpStdio']['root'], modules)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted legacySessionReader observations are incomplete') from error
    try:
        required = ('jsonl_provider_observations_sha256', 'jsonl_provider_inputs_sha256')
        if any(not isinstance(candidate[name], str) or not re.fullmatch('[0-9a-f]{64}', candidate[name]) for name in required):
            raise ValueError('JSONL provider Source identity is missing')
        if not isinstance(candidate['jsonl_provider_modules'], dict) or not isinstance(candidate['jsonl_provider_assets'], dict):
            raise ValueError('JSONL provider file closure is missing')
        validate_jsonl_provider(report.get('jsonlProvider'), report['mcpStdio']['root'],
            candidate['jsonl_provider_observations_sha256'], candidate['jsonl_provider_inputs_sha256'],
            candidate['jsonl_provider_modules'], candidate['jsonl_provider_assets'])
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted jsonlProvider observations are incomplete') from error
    try:
        validate_tool_scheduler(report.get('toolScheduler'), Path(report['mcpStdio']['root']),
                                candidate['tool_scheduler_observations_sha256'], candidate['tool_scheduler_modules'])
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted toolScheduler observations are incomplete') from error
    try:
        validate_http_redirect(report.get('httpRedirect'), Path(report['mcpStdio']['root']),
                               candidate['http_redirect_observations_sha256'], candidate['http_redirect_modules'])
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted httpRedirect observations are incomplete') from error
    try:
        validate_javascript_workflow(report.get('javascriptWorkflow'), Path(report['mcpStdio']['root']),
            candidate['javascript_workflow_observations_sha256'], candidate['javascript_workflow_modules'],
            candidate['javascript_workflow_assets'], check_files=False)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted javascriptWorkflow observations are incomplete') from error
    try:
        validate_runtime_context(report.get('runtimeContext'), Path(report['mcpStdio']['root']),
            candidate['runtime_context_observations_sha256'], candidate['runtime_context_modules'], check_files=False)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted runtimeContext observations are incomplete') from error
    try:
        validate_javascript_ready(report.get('javascriptReady'), Path(report['mcpStdio']['root']),
            candidate['javascript_ready_observations_sha256'], candidate['javascript_ready_modules'],
            candidate['javascript_ready_assets'], check_files=False)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted javascriptReady observations are incomplete') from error
    try:
        validate_javascript_initial(report.get('javascriptInitial'), Path(report['mcpStdio']['root']),
            candidate['javascript_initial_observations_sha256'], candidate['javascript_initial_modules'],
            candidate['javascript_initial_assets'], check_files=False)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted javascriptInitial observations are incomplete') from error
    try:
        if report.get('javascriptErrorsSourceSha256') != candidate['javascript_errors_source_sha256']:
            raise ValueError('JavaScript errors Source file differs')
        if errors_identity(candidate['javascript_errors_source'], check_files=False) != candidate['javascript_errors_observations_sha256']:
            raise ValueError('JavaScript errors approved Source observations differ')
        validate_javascript_errors(report.get('javascriptErrors'), Path(report['mcpStdio']['root']),
            candidate['javascript_errors_observations_sha256'], candidate['javascript_errors_modules'],
            candidate['javascript_errors_assets'], check_files=False)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted javascriptErrors observations are incomplete') from error
    try:
        validate_persistence_read(report.get('persistenceRead'), Path(report['mcpStdio']['root']),
            candidate['persistence_read_observations_sha256'], candidate['persistence_read_modules'],
            candidate['persistence_read_assets'], check_files=False)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted persistenceRead observations are incomplete') from error
    try:
        validate_session_number(report.get('sessionNumber'), Path(report['mcpStdio']['root']),
            candidate['session_number_observations_sha256'], candidate['session_number_modules'], check_files=False)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted sessionNumber observations are incomplete') from error
    try:
        validate_session_diagnostic(report.get('sessionDiagnostic'), Path(report['mcpStdio']['root']),
            candidate['session_diagnostic_observations_sha256'], candidate['session_diagnostic_modules'], check_files=False)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted sessionDiagnostic observations are incomplete') from error
    try:
        validate_session_restore_sign(report.get('sessionRestoreSign'), Path(report['mcpStdio']['root']),
            candidate['session_restore_sign_observations_sha256'], candidate['session_restore_sign_modules'], check_files=False)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted sessionRestoreSign observations are incomplete') from error
    try:
        validate_runtime_full_request(report.get('runtimeFullRequest'), Path(report['mcpStdio']['root']),
            candidate['runtime_full_request_observations_sha256'], candidate['runtime_full_request_modules'], check_files=False)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted runtimeFullRequest observations are incomplete') from error
    try:
        validate_deepseek_error(report.get('deepseekError'), Path(report['mcpStdio']['root']),
            candidate['deepseek_error_observations_sha256'], candidate['deepseek_error_modules'], check_files=False)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted deepseekError consumer differs') from error
    try:
        validate_deepseek_capture(report.get('deepseekCapture'), Path(report['mcpStdio']['root']),
            candidate['deepseek_capture_observations_sha256'], candidate['deepseek_capture_modules'], check_files=False)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted deepseekCapture consumer differs') from error
    try:
        validate_jsonl_sharing(report.get('jsonlSharing'), Path(report['mcpStdio']['root']),
            candidate['jsonl_sharing_observations_sha256'], candidate['jsonl_sharing_modules'], check_files=False)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted jsonlSharing consumer differs') from error
    try:
        validate_canonical_llm(report.get('canonicalLlm'), Path(report['mcpStdio']['root']),
            candidate['canonical_llm_observations_sha256'], candidate['canonical_llm_modules'], check_files=False)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted canonicalLlm consumer differs') from error
    try:
        validate_llm_metadata(report.get('llmMetadata'), Path(report['mcpStdio']['root']),
            candidate['llm_metadata_observations_sha256'], candidate['llm_metadata_modules'], check_files=False)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted llmMetadata consumer differs') from error
    try:
        validate_llm_prepared(report.get('llmPrepared'), Path(report['mcpStdio']['root']),
            candidate['llm_prepared_observations_sha256'], candidate['llm_prepared_modules'], check_files=False)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted llmPrepared consumer differs') from error
    try:
        validate_llm_config(report.get('llmConfig'), Path(report['mcpStdio']['root']),
            candidate['llm_config_observations_sha256'], candidate['llm_config_modules'], check_files=False)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted llmConfig consumer differs') from error
    try:
        if report.get('win32StatSourceSha256') != candidate['win32_stat_source_sha256']:
            raise ValueError('Windows stat Source receipt identity differs')
        stat_validator = validate_win32_stat
        from scripts import current_win32_stat_oracle
        if candidate['win32_stat_source'].get('sourceCommit') == current_win32_stat_oracle.SOURCE_COMMIT:
            stat_validator = current_win32_stat_oracle.validate_runtime
        stat_validator(report.get('win32Stat'), Path(report['mcpStdio']['root']),
            Path(report['mcpStdio']['root']) / 'python.exe', candidate['win32_stat_source'],
            candidate['win32_stat_modules'], check_files=False)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted win32Stat consumer differs') from error
    try:
        if report.get('sdkProfileSourceSha256') != candidate['sdk_profile_source_sha256']:
            raise ValueError('SDK profile Source receipt identity differs')
        sdk_validator = validate_sdk_profile
        from scripts import current_sdk_profile_oracle
        if candidate['sdk_profile_source'].get('sourceCommit') == current_sdk_profile_oracle.SOURCE_COMMIT:
            sdk_validator = current_sdk_profile_oracle.validate_runtime
        sdk_validator(report.get('sdkProfile'), Path(report['mcpStdio']['root']),
            Path(report['mcpStdio']['root']) / 'python.exe', candidate['sdk_profile_source'],
            candidate['sdk_profile_modules'], check_files=False)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted sdkProfile consumer differs') from error
    try:
        if report.get('permissionPresetsSourceSha256') != candidate['permission_presets_source_sha256']:
            raise ValueError('Permission presets Source receipt identity differs')
        if permission_presets_source_digest(candidate['permission_presets_source']) != candidate['permission_presets_source_identity_sha256']:
            raise ValueError('Permission presets frozen Source values or input identities differ')
        validate_permission_presets(report.get('permissionPresets'), Path(report['mcpStdio']['root']),
            Path(report['mcpStdio']['root']) / 'python.exe', candidate['permission_presets_source'],
            candidate['permission_presets_modules'], check_files=False, owned_runtime=True)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted permissionPresets consumer differs') from error
    try:
        if report.get('toolErrorsSourceSha256') != candidate['tool_errors_source_sha256']:
            raise ValueError('Tools Source receipt identity differs')
        if tool_errors_digest(candidate['tool_errors_source']['rows']) != candidate['tool_errors_observations_sha256']:
            raise ValueError('Tools frozen complete Source values differ')
        validate_tool_errors(report.get('toolErrors'), Path(report['mcpStdio']['root']),
            Path(report['mcpStdio']['root']) / 'python.exe', candidate['tool_errors_source'],
            candidate['tool_errors_modules'], check_files=False, owned_runtime=True)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted toolErrors consumer differs') from error
    try:
        if report.get('toolDurableSourceSha256') != candidate['tool_durable_source_sha256']:
            raise ValueError('Tools Source receipt identity differs')
        if tool_durable_digest(candidate['tool_durable_source']['rows']) != candidate['tool_durable_observations_sha256']:
            raise ValueError('Tools frozen complete Source values differ')
        validate_tool_durable(report.get('toolDurable'), Path(report['mcpStdio']['root']),
            Path(report['mcpStdio']['root']) / 'python.exe', candidate['tool_durable_source'],
            candidate['tool_durable_modules'], check_files=False, owned_runtime=True)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted toolDurable consumer differs') from error
    try:
        if report.get('agentDependenciesSourceSha256') != candidate['agent_dependencies_source_sha256']:
            raise ValueError('Tools Source receipt identity differs')
        if agent_dependencies_digest(candidate['agent_dependencies_source']['rows']) != candidate['agent_dependencies_observations_sha256']:
            raise ValueError('Tools frozen complete Source values differ')
        validate_agent_dependencies(report.get('agentDependencies'), Path(report['mcpStdio']['root']),
            Path(report['mcpStdio']['root']) / 'python.exe', candidate['agent_dependencies_source'],
            candidate['agent_dependencies_modules'], check_files=False, owned_runtime=True)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted agentDependencies consumer differs') from error
    try:
        if report.get('askUserSourceSha256') != candidate['ask_user_source_sha256']:
            raise ValueError('Tools Source receipt identity differs')
        if ask_user_digest(candidate['ask_user_source']['rows']) != candidate['ask_user_observations_sha256']:
            raise ValueError('Tools frozen complete Source values differ')
        validate_ask_user(report.get('askUser'), Path(report['mcpStdio']['root']),
            Path(report['mcpStdio']['root']) / 'python.exe', candidate['ask_user_source'],
            candidate['ask_user_modules'], check_files=False, owned_runtime=True)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted askUser consumer differs') from error
    try:
        if report.get('subagentModelsSourceSha256') != candidate['subagent_model_source_sha256']:
            raise ValueError('Tools Source receipt identity differs')
        if subagent_model_digest(candidate['subagent_model_source']['rows']) != candidate['subagent_model_observations_sha256']:
            raise ValueError('Tools frozen complete Source values differ')
        validate_subagent_model(report.get('subagentModels'), Path(report['mcpStdio']['root']),
            Path(report['mcpStdio']['root']) / 'python.exe', candidate['subagent_model_source'],
            candidate['subagent_model_modules'], check_files=False, owned_runtime=True)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted subagentModels consumer differs') from error
    try:
        if report.get('unicodeCarriersSourceSha256') != candidate['unicode_carrier_source_sha256']:
            raise ValueError('Tools Source receipt identity differs')
        if unicode_carrier_digest(candidate['unicode_carrier_source']['rows']) != candidate['unicode_carrier_observations_sha256']:
            raise ValueError('Tools frozen complete Source values differ')
        validate_unicode_carrier(report.get('unicodeCarriers'), Path(report['mcpStdio']['root']),
            Path(report['mcpStdio']['root']) / 'python.exe', candidate['unicode_carrier_source'],
            candidate['unicode_carrier_modules'], check_files=False, owned_runtime=True)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted unicodeCarriers consumer differs') from error
    try:
        if report.get('fsValuesSourceSha256') != candidate['fs_values_source_sha256']:
            raise ValueError('Tools Source receipt identity differs')
        if fs_values_digest(candidate['fs_values_source']['rows']) != candidate['fs_values_observations_sha256']:
            raise ValueError('Tools frozen complete Source values differ')
        validate_fs_values(report.get('fsValues'), Path(report['mcpStdio']['root']),
            Path(report['mcpStdio']['root']) / 'python.exe', candidate['fs_values_source'],
            candidate['fs_values_modules'], check_files=False, owned_runtime=True)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted fsValues consumer differs') from error
    try:
        if report.get('messageValuesSourceSha256') != candidate['message_values_source_sha256']:
            raise ValueError('Tools Source receipt identity differs')
        if message_values_digest(candidate['message_values_source']['rows']) != candidate['message_values_observations_sha256']:
            raise ValueError('Tools frozen complete Source values differ')
        validate_message_values(report.get('messageValues'), Path(report['mcpStdio']['root']),
            Path(report['mcpStdio']['root']) / 'python.exe', candidate['message_values_source'],
            candidate['message_values_modules'], check_files=False, owned_runtime=True)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted messageValues consumer differs') from error
    try:
        validate_host_lifecycle(report.get('exportedHostLifecycle'), Path(report['mcpStdio']['root']),
            Path(report['mcpStdio']['root']) / 'python.exe', candidate['exported_host_lifecycle_sha256'],
            candidate['exported_host_lifecycle_modules'], candidate['exported_host_lifecycle_fixture_sha256'], check_files=False)
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted exportedHostLifecycle consumer differs') from error
    for name, validate in [('queryEngine', validate_query_engine), ('querySchema', validate_query_schema), ('pythonDirectory', validate_python_directory),
                           ('sessionLineage', validate_session_lineage), ('sessionEventTrace', validate_session_event_trace),
                           ('sessionFilters', validate_session_filters), ('sessionRequests', validate_session_requests),
                           ('sessionSnapshots', validate_session_snapshots)]:
        try:
            validate(report.get(name))
            if report[name]['root'] != report['mcpStdio']['root']:
                raise ValueError('Session tracing came from a different runtime')
        except (ValueError, KeyError, TypeError) as error:
            raise RuntimeError('Extracted ' + name + ' observations are incomplete') from error
    if report.get('archiveSha256') != digest(archive) or Path(report['archive']).resolve() != archive.resolve():
        raise RuntimeError('Extracted receipt belongs to a different archive')
    try:
        validate_webserver_reset(report.get('webServerReset'), report['mcpStdio']['root'])
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError('Extracted WebServer reset cleanup is incomplete') from error
    provenance = report.get('provenance', {})
    if provenance.get('product_commit') != candidate['product_commit']:
        raise RuntimeError('Extracted receipt belongs to a different product commit')
    if not candidate['worktree_dirty'] and provenance.get('worktree_dirty') is not False:
        raise RuntimeError('Clean release requires clean archive provenance')
    return report


def regression_retention_path(path):
    absolute = os.path.abspath(path)
    if os.name != 'nt' or absolute.startswith('\\\\?\\'):
        return absolute
    return '\\\\?\\UNC\\' + absolute[2:] if absolute.startswith('\\\\') else '\\\\?\\' + absolute


def retain_regression_workspace(workspace, retained, timeout=1.0):
    """Move a closed owned workspace without replacing a retained observation."""
    source = regression_retention_path(workspace)
    target = regression_retention_path(retained)
    initial = os.lstat(source)
    if os.path.islink(source) or getattr(initial, 'st_file_attributes', 0) & 0x400:
        raise RuntimeError('Refusing linked regression workspace')
    identity = (initial.st_dev, initial.st_ino)
    deadline = time.monotonic() + timeout
    first_failure = None
    while True:
        if os.path.lexists(target):
            if first_failure is not None:
                raise first_failure
            raise FileExistsError('Fresh retained pytest workspace required: ' + target)
        current = os.lstat(source)
        if (current.st_dev, current.st_ino) != identity or os.path.islink(source) or getattr(current, 'st_file_attributes', 0) & 0x400:
            raise RuntimeError('Regression workspace identity changed before retention')
        try:
            os.rename(source, target)
            return
        except OSError as failure:
            if getattr(failure, 'winerror', None) not in (5, 32, 33):
                raise
            if first_failure is None:
                first_failure = failure
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise first_failure
            time.sleep(min(0.02, remaining))


def run_python_regression(python, output, environment, timeout=None, maxfail=1):
    if type(maxfail) is not int or maxfail < 0:
        raise ValueError('Regression maxfail must be a non-negative integer')
    retained = (output / 'pytest-workspace').resolve()
    retained.relative_to(output.resolve())
    if retained.exists():
        raise RuntimeError('Fresh retained pytest workspace required')
    parent = (ROOT / '.goose/out').resolve()
    temporary_parent = Path(tempfile.gettempdir()).resolve()
    try:
        temporary_parent.relative_to(ROOT.resolve())
    except ValueError:
        pass
    else:
        raise RuntimeError('Regression execution workspace must be outside the repository')
    # Retention is an atomic directory rename, never a copy that follows links.
    if os.stat(temporary_parent).st_dev != os.stat(output).st_dev:
        raise RuntimeError('Set TEMP to an external directory on the output volume for atomic regression retention')
    workspace = Path(tempfile.mkdtemp(prefix='g-', dir=str(temporary_parent))).resolve()
    workspace.relative_to(temporary_parent)
    (output / 'pytest-workspace-mapping.json').write_text(json.dumps(dict(
        format='dsh-release-workspace@2', temporary_parent=str(temporary_parent),
        execution_path=str(workspace), retained_path=str(retained), timeout_seconds=timeout, maxfail=maxfail,
        scope='Fresh owned short system-temp execution path outside the repository. Atomic retention after pytest, including failure/timeout; raw observations retain execution paths.'), indent=2) + '\n', encoding='utf-8')
    primary_failure = None
    exitstatus = None
    owned_output = False
    regression_environment = dict(environment)
    regression_environment.pop('DSH_RELEASE_PYTEST_OUTPUT', None)
    regression_environment['DSH_RELEASE_COLLECTION_REPORT'] = str((output / 'pytest-collection.json').resolve())
    try:
        output.resolve().relative_to(parent)
        owned_output = True
        regression_environment['DSH_RELEASE_PYTEST_OUTPUT'] = str(output.resolve())
    except ValueError:
        pass
    try:
        exitstatus = run([python, '-m', 'pytest', 'tests', '-p', 'scripts.release_pytest_collection', '-ra', '--maxfail=' + str(maxfail), '--junitxml=' + str(output / 'pytest.xml'),
            '--basetemp=' + str(workspace)], 'pytest', output, env=regression_environment, timeout=timeout, accepted=(0, 1))
        if exitstatus == 1:
            primary_failure = RuntimeError('pytest failed (1); see ' + str(output / 'pytest.log'))
    except BaseException as failure:
        primary_failure = failure
        raise
    finally:
        if workspace.exists():
            try:
                retain_regression_workspace(workspace, retained)
            except Exception as retention_failure:
                try:
                    (output / 'pytest-retention-failure.json').write_text(json.dumps(dict(
                        name=type(retention_failure).__name__, message=str(retention_failure)), indent=2) + '\n', encoding='utf-8')
                except OSError:
                    if primary_failure is None:
                        raise
                if primary_failure is None:
                    raise

    if owned_output and exitstatus in (0, 1):
        try:
            prune_completed_regression(parent, output)
            prune_preflight_copies(parent, output, ROOT)
        except Exception as cleanup_failure:
            if exitstatus != 1:
                raise
            try:
                (output / 'pytest-artifact-cleanup-failure.json').write_text(json.dumps(dict(
                    name=type(cleanup_failure).__name__, message=str(cleanup_failure)), indent=2) + '\n', encoding='utf-8')
            except OSError:
                pass
    if exitstatus == 1:
        raise primary_failure


def verify(args, output):
    if getattr(args, 'current', False):
        from scripts.current_release_gate import verify as verify_current
        return verify_current(args, output)
    if sys.platform != 'win32' or sys.version_info[:3] != (3, 8, 10):
        raise RuntimeError('run this gate with Windows Python 3.8.10')
    browser = Path(args.browser or os.environ.get('DSH_TEST_CHROMIUM', '')).resolve()
    if not browser.is_file():
        raise RuntimeError('a real Chromium executable is required: use --browser or DSH_TEST_CHROMIUM')
    if subprocess.check_output(['node', '--version'], encoding='utf-8').strip() != NODE_VERSION:
        raise RuntimeError('development oracle requires pinned Node ' + NODE_VERSION[1:])
    baseline = json.loads((ROOT / 'migration/baseline.json').read_text(encoding='utf-8'))
    actual = git('rev-parse', 'HEAD', root=ROOT / 'reference')
    if actual != baseline['target_upstream'] or git('status', '--porcelain', root=ROOT / 'reference'):
        raise RuntimeError('initialize an unchanged pinned reference submodule before running the gate')
    candidate = {'product_commit': git('rev-parse', 'HEAD'),
                 'worktree_dirty': bool(git('status', '--porcelain'))}
    if candidate['worktree_dirty'] and not args.allow_dirty:
        raise RuntimeError('release requires a clean checkout; --allow-dirty produces only a non-publishable preview')
    candidate['frontend'] = json.loads((ROOT / 'scripts/frontend-inputs.json').read_text(encoding='utf-8'))
    from scripts.ucrt_inputs import verify_pinned_ucrt
    candidate['ucrt_input'] = verify_pinned_ucrt(ROOT)
    from scripts.office_runtime_inputs import office_runtime_source, verified_manifest
    office_source = office_runtime_source(ROOT, getattr(args, 'office_runtime', None))
    candidate['office_runtime_input'] = verified_manifest(office_source)
    from scripts.browser108_gate import validate_input as validate_browser108_input
    browser108 = getattr(args, 'browser108', None) or os.environ.get('DSH_TEST_CHROMIUM108')
    if not browser108:
        raise RuntimeError('release requires the fixed Chromium 108 observer: use --browser108')
    observer108 = validate_browser108_input(browser108)
    from dsh.host.browser_compat.plugin import SCRIPT as browser_compatibility_script
    candidate['browserCompatibility'] = dict(observer108,
        adapter_sha256=hashlib.sha256(browser_compatibility_script.encode('utf-8')).hexdigest())
    python = str(ROOT / '.venv/Scripts/python.exe')
    environment = release_environment(browser)
    environment['DSH_TEST_CHROMIUM108'] = str(Path(browser108).resolve())
    if args.prepare:
        if not Path(python).is_file():
            run([sys.executable, '-m', 'venv', str(ROOT / '.venv')], 'venv', output, env=environment)
        run([python, '-m', 'ensurepip'], 'ensurepip', output, env=environment)
        run([python, '-m', 'pip', 'install', 'pip==25.0.1'], 'installer', output, env=environment)
        run([python, '-m', 'pip', 'install', '--only-binary=:all:', '-r', 'requirements-dev.lock'],
            'python-dependencies', output, env=environment, timeout=1200)
        prepare_node_dependencies(output, environment)
    output_root = ROOT / '.goose/out'
    cleanup = dict(regressions=prune_previous_regressions(output_root), focused=[], expired_manifests=[])
    cleanup['preflight_copies'] = prune_previous_preflight_copies(output_root, ROOT)
    focus_folder = output_root / 'acp-a4-work'
    if focus_folder.is_dir():
        cleanup['focused'] = prune_finished_focus_runs(output_root, focus_folder)
        cleanup['expired_manifests'] = expire_finished_manifests(output_root, focus_folder)
    (output / 'process-artifacts-pruned.json').write_text(json.dumps(cleanup, indent=2) + '\n', encoding='utf-8')
    before = source_snapshot()
    from scripts.ripgrep_runtime_gate import REQUIRED_MODULES as SEARCH_MODULES
    candidate['native_search_modules'] = {name: before[name] for name in SEARCH_MODULES}
    inputs = output / 'inputs.json'
    inputs.write_text(json.dumps(before, indent=2) + '\n', encoding='utf-8')
    run([python, 'scripts/migration.py', 'check'], 'migration-records', output, env=environment)
    run_browser_compatibility_semantics('node', ROOT / 'reference', observer108['binary'], browser, output, environment)
    run([python, 'scripts/build_portable.py', '--office-runtime', str(office_source.parent)],
        'portable-build', output, env=environment)
    regression = output / 'pytest.xml'
    run_python_regression(python, output, environment, timeout=getattr(args, 'regression_timeout', None))
    regression_result = validate_regression(regression)
    for config in OFFICIAL_CONFIGS:
        run(['node', '--expose-internals', 'scripts/oracles/official/node_modules/vitest/vitest.mjs',
             'run', '--config', 'scripts/oracles/vitest.' + config + '.config.mts'],
            'official-' + config, output, env=environment)
    receipts = {}
    upstream_delta = output / 'upstream-delta.json'
    run([python, 'scripts/upstream_delta.py', '--base', actual + '^', '--target', actual,
         '--output', str(upstream_delta)], 'upstream-delta', output, env=environment)
    delta_report = json.loads(upstream_delta.read_text(encoding='utf-8'))
    if (delta_report.get('result') != 'observed' or delta_report.get('source_pin') != actual
            or delta_report.get('target_commit') != actual or delta_report.get('unchanged_checkout') != actual
            or delta_report.get('base_commit') != git('rev-parse', actual + '^', root=ROOT / 'reference')
            or delta_report.get('inventory_sha256') != digest(ROOT / 'migration/modules.json')):
        raise RuntimeError('Read-only upstream delta Source identity differs')
    receipts['upstream-delta'] = digest(upstream_delta)
    for driver in PAIRED_DRIVERS:
        name = driver.replace('_', '-') + '-paired'
        path = output / (name + '.json')
        path.unlink(missing_ok=True)
        run([python, 'scripts/' + driver + '_oracle.py', '--output', str(path)], name, output, env=environment)
        validate_paired(path)
        receipts[name] = digest(path)
    unicode_source = output / 'query-unicode-paired.source.json'
    unicode_digest, unicode_locale = unicode_source_identity(json.loads(unicode_source.read_text(encoding='utf-8')))
    candidate['query_unicode_observations_sha256'] = unicode_digest
    candidate['query_unicode_locale'] = unicode_locale
    text_source = output / 'session-text-paired.source.json'
    text_inputs = output / 'session-text-paired.inputs.json'
    text_digest, text_locale = text_source_identity(json.loads(text_source.read_text(encoding='utf-8')))
    candidate['session_text_observations_sha256'] = text_digest
    candidate['session_text_locale'] = text_locale
    candidate['session_text_inputs_sha256'] = digest(text_inputs)
    tools_source = output / 'session-tools-paired.source.json'
    candidate['session_tools_observations_sha256'] = tools_source_identity(json.loads(tools_source.read_text(encoding='utf-8')))
    candidate['session_tools_modules'] = tools_module_hashes(ROOT)
    format_source = output / 'sqlite-format-paired.source.json'
    format_inputs = output / 'sqlite-format-paired.inputs.json'
    format_digest, frames_digest = format_source_identity(json.loads(format_source.read_text(encoding='utf-8')))
    candidate['sqlite_format_observations_sha256'] = format_digest
    candidate['sqlite_format_frames_sha256'] = frames_digest
    candidate['sqlite_format_inputs_sha256'] = digest(format_inputs)
    candidate['sqlite_format_modules'] = format_module_hashes(ROOT)
    candidate['sqlite_format_assets'] = format_asset_hashes(ROOT)
    rc1_output = output / 'rc1-capabilities'
    run([python, 'scripts/rc1_capabilities_oracle.py', '--output', str(rc1_output)],
        'rc1-capabilities', output, env=environment)
    rc1_report = json.loads((rc1_output / 'report.json').read_text(encoding='utf-8'))
    if rc1_report.get('status') != 'matched':
        raise RuntimeError('rc1 capability observations differ')
    native_rc1 = rc1_report['native_runtime']
    candidate['rc1_observations_sha256'] = native_rc1['sourceObservationsSha256']
    candidate['rc1_inputs_sha256'] = native_rc1['inputSha256']
    candidate['rc1_modules'] = native_rc1['modules']
    validate_rc1_capabilities(native_rc1, ROOT, candidate['rc1_observations_sha256'], candidate['rc1_inputs_sha256'])
    receipts['rc1-capabilities'] = digest(rc1_output / 'report.json')
    legacy_reader = output / 'legacy-session-reader.json'
    run([python, 'scripts/legacy_session_reader_oracle.py', '--output', str(legacy_reader)],
        'legacy-session-reader', output, env=environment)
    candidate['legacy_reader_modules'] = legacy_reader_hashes(ROOT)
    receipts['legacy-session-reader'] = digest(legacy_reader)
    jsonl_source = output / 'jsonl-provider-paired.source.json'
    jsonl_inputs = output / 'jsonl-provider-paired.inputs.json'
    candidate['jsonl_provider_observations_sha256'] = jsonl_source_identity(json.loads(jsonl_source.read_text(encoding='utf-8')))
    candidate['jsonl_provider_inputs_sha256'] = digest(jsonl_inputs)
    candidate['jsonl_provider_modules'] = provider_hashes(ROOT, JSONL_MODULES)
    candidate['jsonl_provider_assets'] = provider_hashes(ROOT, JSONL_ASSETS)
    scheduler_source = output / 'tool-scheduler-paired.source.json'
    scheduler_native = output / 'tool-scheduler-paired.native.json'
    candidate['tool_scheduler_observations_sha256'] = scheduler_identity(json.loads(scheduler_source.read_text(encoding='utf-8')))
    candidate['tool_scheduler_modules'] = json.loads(scheduler_native.read_text(encoding='utf-8'))['modules']
    redirect_source = output / 'http-redirect-paired.source.json'
    redirect_native = output / 'http-redirect-paired.native.json'
    candidate['http_redirect_observations_sha256'] = redirect_identity(json.loads(redirect_source.read_text(encoding='utf-8')))
    candidate['http_redirect_modules'] = json.loads(redirect_native.read_text(encoding='utf-8'))['modules']
    javascript_source = output / 'javascript-workflow-paired.source.json'
    javascript_native = output / 'javascript-workflow-paired.native.json'
    javascript_report = json.loads(javascript_native.read_text(encoding='utf-8'))
    candidate['javascript_workflow_observations_sha256'] = javascript_identity(json.loads(javascript_source.read_text(encoding='utf-8')))
    candidate['javascript_workflow_modules'] = javascript_report['modules']
    candidate['javascript_workflow_assets'] = javascript_report['assets']
    runtime_context_source = output / 'runtime-context-paired.source.json'
    runtime_context_native = output / 'runtime-context-paired.native.json'
    candidate['runtime_context_observations_sha256'] = runtime_context_identity(json.loads(runtime_context_source.read_text(encoding='utf-8')))
    candidate['runtime_context_modules'] = json.loads(runtime_context_native.read_text(encoding='utf-8'))['modules']
    ready_source = output / 'javascript-ready-paired.source.json'
    ready_native = output / 'javascript-ready-paired.native.json'
    ready_report = json.loads(ready_native.read_text(encoding='utf-8'))
    candidate['javascript_ready_observations_sha256'] = ready_identity(json.loads(ready_source.read_text(encoding='utf-8')))
    candidate['javascript_ready_modules'] = ready_report['modules']
    candidate['javascript_ready_assets'] = ready_report['assets']
    initial_source = output / 'javascript-initial-paired.source.json'
    initial_native = output / 'javascript-initial-paired.native.json'
    initial_report = json.loads(initial_native.read_text(encoding='utf-8'))
    candidate['javascript_initial_observations_sha256'] = initial_identity(json.loads(initial_source.read_text(encoding='utf-8')))
    candidate['javascript_initial_modules'] = initial_report['modules']
    candidate['javascript_initial_assets'] = initial_report['assets']
    errors_source = output / 'javascript-errors-paired.source.json'
    errors_native = output / 'javascript-errors-paired.native.json'
    errors_report = json.loads(errors_native.read_text(encoding='utf-8'))
    candidate['javascript_errors_source'] = json.loads(errors_source.read_text(encoding='utf-8'))
    candidate['javascript_errors_observations_sha256'] = errors_identity(candidate['javascript_errors_source'])
    candidate['javascript_errors_source_sha256'] = digest(errors_source)
    candidate['javascript_errors_modules'] = errors_report['modules']
    candidate['javascript_errors_assets'] = errors_report['assets']
    read_source = output / 'persistence-read-paired.source.json'
    read_native = output / 'persistence-read-paired.native.json'
    read_report = json.loads(read_native.read_text(encoding='utf-8'))
    candidate['persistence_read_observations_sha256'] = read_identity(json.loads(read_source.read_text(encoding='utf-8')))
    candidate['persistence_read_modules'] = read_report['modules']
    candidate['persistence_read_assets'] = read_report['assets']
    number_source = output / 'session-number-paired.source.json'
    number_native = output / 'session-number-paired.native.json'
    number_report = json.loads(number_native.read_text(encoding='utf-8'))
    candidate['session_number_observations_sha256'] = number_identity(json.loads(number_source.read_text(encoding='utf-8')))
    candidate['session_number_modules'] = number_report['modules']
    diagnostic_source = output / 'session-diagnostic-paired.source.json'
    diagnostic_native = output / 'session-diagnostic-paired.native.json'
    diagnostic_report = json.loads(diagnostic_native.read_text(encoding='utf-8'))
    candidate['session_diagnostic_observations_sha256'] = diagnostic_identity(json.loads(diagnostic_source.read_text(encoding='utf-8')))
    candidate['session_diagnostic_modules'] = diagnostic_report['modules']
    restore_sign_source = output / 'session-restore-sign-paired.source.json'
    restore_sign_native = output / 'session-restore-sign-paired.native.json'
    restore_sign_report = json.loads(restore_sign_native.read_text(encoding='utf-8'))
    candidate['session_restore_sign_observations_sha256'] = restore_sign_identity(json.loads(restore_sign_source.read_text(encoding='utf-8')))
    candidate['session_restore_sign_modules'] = restore_sign_report['modules']
    full_request_source = output / 'runtime-full-request-paired.source.json'
    full_request_native = output / 'runtime-full-request-paired.native.json'
    full_request_report = json.loads(full_request_native.read_text(encoding='utf-8'))
    candidate['runtime_full_request_observations_sha256'] = full_request_identity(json.loads(full_request_source.read_text(encoding='utf-8')))
    candidate['runtime_full_request_modules'] = full_request_report['modules']
    deepseek_error_source = output / 'deepseek-error-paired.source.json'
    deepseek_error_native = output / 'deepseek-error-paired.native.json'
    deepseek_error_report = json.loads(deepseek_error_native.read_text(encoding='utf-8'))
    candidate['deepseek_error_observations_sha256'] = deepseek_error_identity(json.loads(deepseek_error_source.read_text(encoding='utf-8')))
    candidate['deepseek_error_modules'] = deepseek_error_report['modules']
    deepseek_capture_source = output / 'deepseek-capture-paired.source.json'
    deepseek_capture_native = output / 'deepseek-capture-paired.native.json'
    deepseek_capture_report = json.loads(deepseek_capture_native.read_text(encoding='utf-8'))
    candidate['deepseek_capture_observations_sha256'] = deepseek_capture_identity(json.loads(deepseek_capture_source.read_text(encoding='utf-8')))
    candidate['deepseek_capture_modules'] = deepseek_capture_report['modules']
    sharing_source = output / 'jsonl-sharing-paired.source.json'
    sharing_native = output / 'jsonl-sharing-paired.native.json'
    sharing_report = json.loads(sharing_native.read_text(encoding='utf-8'))
    candidate['jsonl_sharing_observations_sha256'] = sharing_identity(json.loads(sharing_source.read_text(encoding='utf-8')))
    candidate['jsonl_sharing_modules'] = sharing_report['modules']
    canonical_llm_source = output / 'canonical-llm-paired.source.json'
    canonical_llm_native = output / 'canonical-llm-paired.native.json'
    canonical_llm_report = json.loads(canonical_llm_native.read_text(encoding='utf-8'))
    candidate['canonical_llm_observations_sha256'] = canonical_llm_identity(json.loads(canonical_llm_source.read_text(encoding='utf-8')))
    candidate['canonical_llm_modules'] = canonical_llm_report['modules']
    llm_metadata_source = output / 'llm-metadata-paired.source.json'
    llm_metadata_native = output / 'llm-metadata-paired.native.json'
    llm_metadata_report = json.loads(llm_metadata_native.read_text(encoding='utf-8'))
    candidate['llm_metadata_observations_sha256'] = llm_metadata_identity(json.loads(llm_metadata_source.read_text(encoding='utf-8')))
    candidate['llm_metadata_modules'] = llm_metadata_report['modules']
    llm_prepared_source = output / 'llm-prepared-paired.source.json'
    llm_prepared_native = output / 'llm-prepared-paired.native.json'
    llm_prepared_report = json.loads(llm_prepared_native.read_text(encoding='utf-8'))
    candidate['llm_prepared_observations_sha256'] = llm_prepared_identity(json.loads(llm_prepared_source.read_text(encoding='utf-8')))
    candidate['llm_prepared_modules'] = llm_prepared_report['modules']
    llm_config_source = output / 'llm-config-paired.source.json'
    llm_config_native = output / 'llm-config-paired.native.json'
    llm_config_report = json.loads(llm_config_native.read_text(encoding='utf-8'))
    candidate['llm_config_observations_sha256'] = llm_config_identity(json.loads(llm_config_source.read_text(encoding='utf-8')))
    candidate['llm_config_modules'] = llm_config_report['modules']
    win32_stat_source = output / 'win32-stat-paired.source.json'
    win32_stat_native = output / 'win32-stat-paired.native.json'
    win32_stat_report = json.loads(win32_stat_native.read_text(encoding='utf-8'))
    candidate['win32_stat_source'] = json.loads(win32_stat_source.read_text(encoding='utf-8'))
    win32_stat_identity(candidate['win32_stat_source'], ROOT / 'reference')
    candidate['win32_stat_source_sha256'] = digest(win32_stat_source)
    candidate['win32_stat_modules'] = win32_stat_report['modules']
    sdk_profile_source = output / 'sdk-profile-paired.source.json'
    sdk_profile_native = output / 'sdk-profile-paired.native.json'
    sdk_profile_report = json.loads(sdk_profile_native.read_text(encoding='utf-8'))
    candidate['sdk_profile_source'] = json.loads(sdk_profile_source.read_text(encoding='utf-8'))
    sdk_profile_identity(candidate['sdk_profile_source'], ROOT / 'reference')
    candidate['sdk_profile_source_sha256'] = digest(sdk_profile_source)
    candidate['sdk_profile_modules'] = sdk_profile_report['modules']
    permission_presets_source = output / 'permission-presets-paired.source.json'
    permission_presets_native = output / 'permission-presets-paired.native.json'
    permission_presets_report = json.loads(permission_presets_native.read_text(encoding='utf-8'))
    candidate['permission_presets_source'] = json.loads(permission_presets_source.read_text(encoding='utf-8'))
    permission_presets_identity(candidate['permission_presets_source'], ROOT / 'reference')
    candidate['permission_presets_source_sha256'] = digest(permission_presets_source)
    candidate['permission_presets_source_identity_sha256'] = permission_presets_source_digest(candidate['permission_presets_source'])
    candidate['permission_presets_modules'] = permission_presets_report['modules']
    tool_errors_source = output / 'tool-errors-paired.source.json'
    tool_errors_native = output / 'tool-errors-paired.native.json'
    tool_errors_report = json.loads(tool_errors_native.read_text(encoding='utf-8'))
    candidate['tool_errors_source'] = json.loads(tool_errors_source.read_text(encoding='utf-8'))
    candidate['tool_errors_observations_sha256'] = tool_errors_identity(candidate['tool_errors_source'], ROOT / 'reference')
    candidate['tool_errors_source_sha256'] = digest(tool_errors_source)
    candidate['tool_errors_modules'] = tool_errors_report['imports']
    tool_durable_source = output / 'tool-durable-paired.source.json'
    tool_durable_native = output / 'tool-durable-paired.native.json'
    tool_durable_report = json.loads(tool_durable_native.read_text(encoding='utf-8'))
    candidate['tool_durable_source'] = json.loads(tool_durable_source.read_text(encoding='utf-8'))
    candidate['tool_durable_observations_sha256'] = tool_durable_identity(candidate['tool_durable_source'], ROOT / 'reference')
    candidate['tool_durable_source_sha256'] = digest(tool_durable_source)
    candidate['tool_durable_modules'] = tool_durable_report['imports']
    agent_dependencies_source = output / 'agent-dependencies-paired.source.json'
    agent_dependencies_native = output / 'agent-dependencies-paired.native.json'
    agent_dependencies_report = json.loads(agent_dependencies_native.read_text(encoding='utf-8'))
    candidate['agent_dependencies_source'] = json.loads(agent_dependencies_source.read_text(encoding='utf-8'))
    candidate['agent_dependencies_observations_sha256'] = agent_dependencies_identity(candidate['agent_dependencies_source'], ROOT / 'reference')
    candidate['agent_dependencies_source_sha256'] = digest(agent_dependencies_source)
    candidate['agent_dependencies_modules'] = agent_dependencies_report['imports']
    ask_user_source = output / 'ask-user-paired.source.json'
    ask_user_native = output / 'ask-user-paired.native.json'
    ask_user_report = json.loads(ask_user_native.read_text(encoding='utf-8'))
    candidate['ask_user_source'] = json.loads(ask_user_source.read_text(encoding='utf-8'))
    candidate['ask_user_observations_sha256'] = ask_user_identity(candidate['ask_user_source'], ROOT / 'reference')
    candidate['ask_user_source_sha256'] = digest(ask_user_source)
    candidate['ask_user_modules'] = ask_user_report['imports']
    subagent_model_source = output / 'subagent-model-paired.source.json'
    subagent_model_native = output / 'subagent-model-paired.native.json'
    subagent_model_report = json.loads(subagent_model_native.read_text(encoding='utf-8'))
    candidate['subagent_model_source'] = json.loads(subagent_model_source.read_text(encoding='utf-8'))
    candidate['subagent_model_observations_sha256'] = subagent_model_identity(candidate['subagent_model_source'], ROOT / 'reference')
    candidate['subagent_model_source_sha256'] = digest(subagent_model_source)
    candidate['subagent_model_modules'] = subagent_model_report['imports']
    unicode_carrier_source = output / 'unicode-carrier-paired.source.json'
    unicode_carrier_native = output / 'unicode-carrier-paired.native.json'
    unicode_carrier_report = json.loads(unicode_carrier_native.read_text(encoding='utf-8'))
    candidate['unicode_carrier_source'] = json.loads(unicode_carrier_source.read_text(encoding='utf-8'))
    candidate['unicode_carrier_observations_sha256'] = unicode_carrier_identity(candidate['unicode_carrier_source'], ROOT / 'reference')
    candidate['unicode_carrier_source_sha256'] = digest(unicode_carrier_source)
    candidate['unicode_carrier_modules'] = unicode_carrier_report['imports']
    fs_values_source = output / 'fs-values-paired.source.json'
    fs_values_native = output / 'fs-values-paired.native.json'
    fs_values_report = json.loads(fs_values_native.read_text(encoding='utf-8'))
    candidate['fs_values_source'] = json.loads(fs_values_source.read_text(encoding='utf-8'))
    candidate['fs_values_observations_sha256'] = fs_values_identity(candidate['fs_values_source'], ROOT / 'reference')
    candidate['fs_values_source_sha256'] = digest(fs_values_source)
    candidate['fs_values_modules'] = fs_values_report['imports']
    message_values_source = output / 'message-values-paired.source.json'
    message_values_native = output / 'message-values-paired.native.json'
    message_values_report = json.loads(message_values_native.read_text(encoding='utf-8'))
    candidate['message_values_source'] = json.loads(message_values_source.read_text(encoding='utf-8'))
    candidate['message_values_observations_sha256'] = message_values_identity(candidate['message_values_source'], ROOT / 'reference')
    candidate['message_values_source_sha256'] = digest(message_values_source)
    candidate['message_values_modules'] = message_values_report['imports']
    host_lifecycle = observe_host_lifecycle(ROOT, python, output / 'host-lifecycle-root.json')
    candidate['exported_host_lifecycle_sha256'] = host_lifecycle_digest(host_lifecycle)
    candidate['exported_host_lifecycle_modules'] = host_lifecycle['imports']
    candidate['exported_host_lifecycle_fixture_sha256'] = host_lifecycle['fixtureSha256']
    raw = output / 'cordis-raw.json'
    raw.unlink(missing_ok=True)
    run([python, 'scripts/cordis_oracle.py', '--output', str(raw)],
        'cordis-raw', output, accepted=(0, 1), env=environment)
    acceptance = output / 'cordis-acceptance.json'
    acceptance.unlink(missing_ok=True)
    run([python, 'scripts/cordis_acceptance.py', str(raw), '--output', str(acceptance)],
        'cordis-acceptance', output, env=environment)
    if json.loads(acceptance.read_text(encoding='utf-8')).get('result') != 'passed':
        raise RuntimeError('Cordis scoped adaptation was not accepted')
    receipts['cordis-raw'] = digest(raw)
    receipts['cordis-acceptance'] = digest(acceptance)
    archive = ROOT / PORTABLE_ARCHIVE
    extracted = output / 'portable-extracted.json'
    extracted.unlink(missing_ok=True)
    command = [python, 'scripts/verify_portable.py', '--archive', str(archive),
               '--browser108', observer108['binary'], '--rc1-inputs', str(rc1_output / 'inputs.json'),
               '--rc1-source', str(rc1_output / 'source.json'),
               '--browser', str(browser), '--output', str(extracted), '--unicode-source', str(unicode_source),
               '--text-source', str(text_source), '--text-inputs', str(text_inputs), '--tools-source', str(tools_source),
               '--format-source', str(format_source), '--format-inputs', str(format_inputs),
               '--scheduler-source', str(scheduler_source), '--scheduler-native', str(scheduler_native),
               '--redirect-source', str(redirect_source), '--redirect-native', str(redirect_native),
               '--javascript-source', str(javascript_source), '--javascript-native', str(javascript_native),
               '--context-source', str(runtime_context_source), '--context-native', str(runtime_context_native),
               '--ready-source', str(ready_source), '--ready-native', str(ready_native),
               '--initial-source', str(initial_source), '--initial-native', str(initial_native),
               '--read-source', str(read_source), '--read-native', str(read_native),
               '--number-source', str(number_source), '--number-native', str(number_native),
               '--diagnostic-source', str(diagnostic_source), '--diagnostic-native', str(diagnostic_native),
               '--restore-sign-source', str(restore_sign_source), '--restore-sign-native', str(restore_sign_native),
               '--full-request-source', str(full_request_source), '--full-request-native', str(full_request_native),
               '--deepseek-error-source', str(deepseek_error_source), '--deepseek-error-native', str(deepseek_error_native),
               '--deepseek-capture-source', str(deepseek_capture_source), '--deepseek-capture-native', str(deepseek_capture_native),
               '--sharing-source', str(sharing_source), '--sharing-native', str(sharing_native),
               '--canonical-llm-source', str(canonical_llm_source), '--canonical-llm-native', str(canonical_llm_native),
               '--llm-metadata-source', str(llm_metadata_source), '--llm-metadata-native', str(llm_metadata_native),
               '--llm-prepared-source', str(llm_prepared_source), '--llm-prepared-native', str(llm_prepared_native),
               '--llm-config-source', str(llm_config_source), '--llm-config-native', str(llm_config_native),
               '--win32-stat-source', str(win32_stat_source), '--win32-stat-native', str(win32_stat_native),
               '--sdk-profile-source', str(sdk_profile_source), '--sdk-profile-native', str(sdk_profile_native),
               '--permission-presets-source', str(permission_presets_source), '--permission-presets-native', str(permission_presets_native),
               '--tool-errors-source', str(tool_errors_source), '--tool-errors-native', str(tool_errors_native),
               '--tool-durable-source', str(tool_durable_source), '--tool-durable-native', str(tool_durable_native),
               '--agent-dependencies-source', str(agent_dependencies_source), '--agent-dependencies-native', str(agent_dependencies_native),
               '--ask-user-source', str(ask_user_source), '--ask-user-native', str(ask_user_native),
               '--subagent-model-source', str(subagent_model_source), '--subagent-model-native', str(subagent_model_native),
               '--unicode-carrier-source', str(unicode_carrier_source), '--unicode-carrier-native', str(unicode_carrier_native),
               '--fs-values-source', str(fs_values_source), '--fs-values-native', str(fs_values_native),
               '--message-values-source', str(message_values_source), '--message-values-native', str(message_values_native),
               '--javascript-errors-source', str(errors_source), '--javascript-errors-native', str(errors_native)]
    if not candidate['worktree_dirty']:
        command += ['--expected-commit', candidate['product_commit']]
    # Three additional independently bounded 108 profile observers (300s each)
    # join the existing extracted gate. Individual observer deadlines stay fixed.
    run(command, 'portable-extracted', output, env=environment, timeout=1500)
    validate_extracted(extracted, archive, candidate)
    if verified_manifest(office_source) != candidate['office_runtime_input']:
        raise RuntimeError('Pinned offline Office runtime inputs changed during verification')
    receipts['portable-extracted'] = digest(extracted)
    if source_snapshot() != before or git('rev-parse', 'HEAD') != candidate['product_commit']:
        raise RuntimeError('candidate inputs changed during verification')
    if git('rev-parse', 'HEAD', root=ROOT / 'reference') != actual or git('status', '--porcelain', root=ROOT / 'reference'):
        raise RuntimeError('reference changed during verification')
    from scripts.fs_fixture_workspace import cleanup as cleanup_fs_fixtures
    fs_fixture_cleanup = cleanup_fs_fixtures(output / 'fs-values-paired.json')
    return dict(candidate, result='development-preview' if candidate['worktree_dirty'] else 'passed',
                publishable=not candidate['worktree_dirty'], target_upstream=actual,
                python=sys.version, platform=sys.platform, node=NODE_VERSION, browser=str(browser),
                regression=regression_result, input_manifest_sha256=digest(inputs), receipts=receipts,
                archive=str(archive), archive_sha256=digest(archive), fsFixtureCleanup=fs_fixture_cleanup,
                scope='Current Windows complete gate; selected paired contracts, original browser and extracted runtime; not full parity or Win7 certification.')


def positive_seconds(value):
    try:
        seconds = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError('regression timeout must be a positive integer')
    if seconds <= 0:
        raise argparse.ArgumentTypeError('regression timeout must be a positive integer')
    return seconds


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    # CLI qualification always uses the current production contract. The
    # retained validator implementation remains callable by parser unit tests.
    parser.set_defaults(current=True)
    parser.add_argument('--node', type=Path, help='Pinned Node 24.9.0 development observer')
    parser.add_argument('--source-test-node', type=Path, help='Pinned Node 24.13.1 Windows Source unit-test runtime')
    parser.add_argument('--python32', type=Path, help='Python3.8.10 x86 base runtime')
    parser.add_argument('--site-packages32', type=Path, help='Approved x86 dependency environment')
    parser.add_argument('--site-packages', type=Path, help='Approved x64 dependency environment')
    parser.add_argument('--electron64', type=Path, help='Pinned Electron22 x64 archive')
    parser.add_argument('--electron32', type=Path, help='Pinned Electron22 ia32 archive')
    parser.add_argument('--nsis', type=Path, help='Pinned NSIS archive')
    parser.add_argument('--prepare', action='store_true', help='Install pinned development dependencies before verification')
    parser.add_argument('--browser', help='Absolute Chromium executable; defaults to DSH_TEST_CHROMIUM')
    parser.add_argument('--browser108', help='Fixed Chromium 108 executable; defaults to DSH_TEST_CHROMIUM108')
    parser.add_argument('--office-runtime', type=Path,
                        help='Approved offline Office input root; defaults to DSH_OFFICE_RUNTIME_INPUT_ROOT')
    parser.add_argument('--allow-dirty', action='store_true', help='Verify a non-publishable development preview, never a release')
    parser.add_argument('--regression-timeout', type=positive_seconds, metavar='SECONDS',
                        help='Optional total pytest budget; by default only individual operation deadlines apply')
    parser.add_argument('--output-dir', type=Path, default=ROOT / '.goose/out/release-gate')
    args = parser.parse_args(argv)
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    summary_path = output / 'summary.json'
    summary_path.unlink(missing_ok=True)
    try:
        summary = verify(args, output)
    except Exception as error:
        summary = dict(result='failed', publishable=False, failure=str(error))
    summary_path.write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(dict(result=summary['result'], publishable=summary['publishable'],
                          reports=str(output), failure=summary.get('failure'))), flush=True)
    return 1 if summary['result'] == 'failed' else 0


if __name__ == '__main__':
    raise SystemExit(main())
