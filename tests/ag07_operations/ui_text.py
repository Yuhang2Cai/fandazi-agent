"""AG07界面文本采集：保留设备原始输出，拒绝空输出或转换结果冒充原生证据。

不负责启动设备或发业务。调用者传入已核归属且计数的ADB执行器；最多四条命令，
失败保存原始返回并只清理本次唯一路径。另提供Maestro原生结构读取适配，
派生XML仅供已有文本消费者使用，原生JSON必须同时保留。两路径之间不自动重试或兜底。
"""
import json,sys,uuid
from pathlib import Path
import xml.etree.ElementTree as ET


def decode_maestro_output(raw):
    """读取显式UTF-8标准流；调用者须设置JVM stdout/stderr编码并先保存原始字节。

    Windows的file.encoding不保证标准流也是UTF-8，因此禁止errors=replace或猜编码重试。
    """
    if not isinstance(raw,bytes):raise ValueError('capture_command_shape')
    try:text=raw.decode('utf-8',errors='strict')
    except UnicodeDecodeError as error:raise ValueError('ui_output_encoding') from error
    if '\ufffd' in text:raise ValueError('ui_output_encoding')
    return text


def capture(execute,root,phase):
    """返回真实XML路径；execute接收参数列表并返回exit/stdout/stderr，任何失败不重试。"""
    if phase not in ('preflight','resumed','prepare','correct','fresh','confirm','refund','saturation'):raise ValueError('unregistered_capture_phase')
    root=Path(root);journal=root/(phase+'-text-commands.json');output=root/(phase+'-ui.xml')
    if journal.exists() or output.exists():raise ValueError('capture_already_attempted')
    target='/data/local/tmp/ag07-ui-'+uuid.uuid4().hex+'.xml';rows=[];owned=False
    def command(args):
        """每条真实返回先完整留存；单次最大1MiB文本，错误不会被成功退出码覆盖。"""
        result=execute(args)
        if not isinstance(result,dict) or set(result)!={'exit','stdout','stderr'}:raise ValueError('capture_command_shape')
        if any(not isinstance(result[k],str) or len(result[k].encode('utf-8'))>1024*1024 for k in ('stdout','stderr')):raise ValueError('capture_byte_budget')
        rows.append({'args':args,**result});journal.write_text(json.dumps(rows,ensure_ascii=True,indent=2),'utf-8')
        if result['exit']!=0:raise ValueError('ui_text_command_failed:'+str(result['exit']))
        return result['stdout']
    try:
        # 必须在自己生成的唯一文件不存在时才认领；已有路径绝不覆盖或清理。
        command(['shell','test','!','-e',target]);owned=True
        command(['shell','uiautomator','dump',target])
        raw=command(['exec-out','cat',target]);start=raw.find('<?xml');end=raw.rfind('</hierarchy>')
        if start<0 or end<0:raise ValueError('ui_xml_missing')
        xml=raw[start:end+len('</hierarchy>')];tree=ET.fromstring(xml)
        if tree.tag!='hierarchy' or not list(tree.iter('node')):raise ValueError('ui_xml_missing')
        output.write_text(xml,'utf-8')
        return {'xml':str(output),'journal':str(journal)}
    finally:
        # 缺文件属于无需清理；真实清理错误仍留日志，但不能替换原始采集异常。
        primary=sys.exc_info()[1]
        if owned:
            try:command(['shell','rm','-f','--',target])
            except Exception as cleanup_error:
                if primary is None:raise
                primary.add_note('自有临时文件清理另失败：'+str(cleanup_error))


def capture_maestro(execute,root,phase):
    """单次调用已绑定自有设备的执行器，返回原生JSON及明确标识的派生XML。

    execute无参数并返回exit/stdout/stderr；调用者负责设备归属、超时及进程清理。
    本函数不启动业务或模型，不修补缺失字段；失败即终止，不退回另一采集命令。
    """
    if phase not in ('preflight','resumed','prepare','correct','fresh','confirm','refund','saturation'):
        raise ValueError('unregistered_capture_phase')
    root=Path(root);journal=root/(phase+'-maestro-command.json');output=root/(phase+'-ui.xml')
    native=root/(phase+'-maestro-tree.json')
    if any(p.exists() for p in (journal,output,native)):raise ValueError('capture_already_attempted')
    # 先占用唯一尝试记录，执行异常也不允许同目录自动第二次调用。
    journal.write_text(json.dumps({'status':'started'}),'utf-8')
    result=execute()
    if not isinstance(result,dict) or set(result)!={'exit','stdout','stderr'} or type(result['exit']) is not int:
        raise ValueError('capture_command_shape')
    if any(not isinstance(result[k],str) or len(result[k].encode('utf-8'))>1024*1024 for k in ('stdout','stderr')):
        raise ValueError('capture_byte_budget')
    journal.write_text(json.dumps(result,ensure_ascii=True,indent=2),'utf-8')
    if result['exit']!=0:raise ValueError('ui_maestro_command_failed:'+str(result['exit']))
    # 安装版TreeNode契约已核：attributes字符串映射、children列表及可空布尔状态。
    # 不从输出中截取一个疑似JSON片段，混入提示或截断输出一律拒绝。
    tree=json.loads(result['stdout']);states={'clickable','enabled','focused','checked','selected'}
    hierarchy=ET.Element('hierarchy',{'source':'maestro-json'});count=0;meaningful=False
    def convert(node,parent,depth):
        """逐节点保留原字段和层级；限制节点数/深度，拒绝未知字段及非法XML属性名。"""
        nonlocal count,meaningful
        count+=1
        if count>5000 or depth>80:raise ValueError('ui_tree_budget')
        if not isinstance(node,dict) or set(node)-({'attributes','children'}|states):raise ValueError('ui_tree_shape')
        attrs=node.get('attributes');children=node.get('children')
        if not isinstance(attrs,dict) or not isinstance(children,list):raise ValueError('ui_tree_shape')
        if any(not isinstance(k,str) or not k or not all(c.isalnum() or c in '_.-' for c in k)
               or not (k[0].isalpha() or k[0]=='_') or not isinstance(v,str) for k,v in attrs.items()):
            raise ValueError('ui_tree_attributes')
        # 上游旧驱动可能已吞掉解码错误；不能把损坏的中文标签视为有效界面事实。
        if any('\ufffd' in v for v in attrs.values()):raise ValueError('ui_output_encoding')
        values=dict(attrs)
        for key in states:
            value=node.get(key)
            if value is not None:
                if type(value) is not bool:raise ValueError('ui_tree_state')
                encoded=str(value).lower()
                if key in values and values[key]!=encoded:raise ValueError('ui_tree_conflicting_state')
                values[key]=encoded
        meaningful=meaningful or bool(attrs)
        item=ET.SubElement(parent,'node',values)
        for child in children:convert(child,item,depth+1)
    convert(tree,hierarchy,0)
    if not meaningful:raise ValueError('ui_tree_empty')
    # 原生输出逐字保存；派生XML单列来源，不能称为Android原生dump或补历史缺口。
    native.write_text(result['stdout'],'utf-8')
    xml=ET.tostring(hierarchy,encoding='unicode',xml_declaration=True)
    ET.fromstring(xml)
    output.write_text(xml,'utf-8')
    return {'xml':str(output),'journal':str(journal),'native':str(native),
            'format':'maestro-json-derived-xml','nodes':count}
