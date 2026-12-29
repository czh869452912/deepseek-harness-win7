import copy
import uuid
from typing import Any, Dict


def random_uuid() -> str:
    return str(uuid.uuid4())


def freeze_message(message: Dict[str, Any]) -> Dict[str, Any]:
    from dsh.core.session.json import deep_freeze
    return deep_freeze(copy.deepcopy(message))


freezeMessage = freeze_message


def create_message(input_data: Dict[str, Any]) -> Dict[str, Any]:
    result = dict(input_data)
    result['id'] = random_uuid()
    return freeze_message(result)


createMessage = create_message


def create_user_message(input_data: Dict[str, Any]) -> Dict[str, Any]:
    result = dict(input_data)
    result['role'] = 'user'
    return create_message(result)


createUserMessage = create_user_message


def producer_source(session: Any, kind: str, **metadata: Any) -> Dict[str, Any]:
    """Use the producer's own kind for v4 and the historical wrapper for v3."""
    if getattr(session, 'format_version', 3) == 4:
        return dict(kind=kind, **metadata)
    return dict(kind='plugin', plugin=kind, **metadata)


def is_compact_checkpoint(source: Dict[str, Any]) -> bool:
    return (source.get('kind') == 'compact-checkpoint' or
            (source.get('kind') == 'plugin' and source.get('plugin') == 'compact'))


def create_system_message(text: str, plugin: str, format_version: int = 3) -> Dict[str, Any]:
    if format_version == 4:
        return create_message(dict(role='system', source=dict(kind='system-prompt'),
                                   content=[dict(type='text', text=text)] if text else []))
    return create_message(dict(role='system', source=dict(kind='plugin', plugin=plugin),
                               content=[dict(type='text', text=text)] if text else []))


createSystemMessage = create_system_message


def create_assistant_message(input_data: Dict[str, Any]) -> Dict[str, Any]:
    source = {'kind': 'model'}
    if isinstance(input_data.get('source'), dict):
        source.update(input_data['source'])
    result = {'role': 'assistant', 'source': source}
    if 'content' in input_data:
        result['content'] = input_data['content']
    return create_message(result)


createAssistantMessage = create_assistant_message


def create_tool_result_message(input_data: Dict[str, Any], format_version: int = 3) -> Dict[str, Any]:
    if format_version == 4:
        return create_message(dict(role='tool', source=dict(kind='tool', callId=input_data['callId']),
                                   toolCallId=input_data['callId'], content=input_data['content'],
                                   isError=input_data['isError']))
    source = {'kind': 'tool'}
    block = {'type': 'tool-result'}
    if 'callId' in input_data:
        source['callId'] = input_data['callId']
        block['toolCallId'] = input_data['callId']
    for name in ('content', 'isError'):
        if name in input_data:
            block[name] = input_data[name]
    return create_user_message({'source': source, 'content': [block]})


createToolResultMessage = create_tool_result_message
