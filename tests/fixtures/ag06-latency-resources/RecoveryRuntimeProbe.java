// r4仅验收启动器：完整生产Spring与原鉴权夹具，记录真实JVM/核心类/数据源身份，不修改产品行为。
package ag03.online;

import com.fandazi.FandaziApplication;
import com.fandazi.feature.agent.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.zaxxer.hikari.HikariDataSource;
import java.lang.management.ManagementFactory;
import java.nio.file.*;
import java.util.*;
import javax.sql.DataSource;
import org.springframework.aop.support.AopUtils;
import org.springframework.boot.SpringApplication;
import org.springframework.web.servlet.mvc.method.annotation.RequestMappingHandlerMapping;

/** 不装配Agent或模型，受理/持久化/原键回读全部由原控制器和事务执行。 */
public final class RecoveryRuntimeProbe {
    /** 显式生产配置与原夹具；就绪后直接从本JVM/数据源读取证据，不接受HTTP上传证明。 */
    public static void main(String[] args) throws Exception {
        var context=new SpringApplication(FandaziApplication.class,TaskOnlineFixtureApplication.FixtureConfiguration.class).run(args);
        var record=new LinkedHashMap<String,Object>();
        record.put("pid",ProcessHandle.current().pid());record.put("java_version",System.getProperty("java.runtime.version"));
        record.put("classpath",Arrays.asList(System.getProperty("java.class.path").split(java.util.regex.Pattern.quote(java.io.File.pathSeparator))));
        record.put("jvm_arguments",ManagementFactory.getRuntimeMXBean().getInputArguments());
        // 业务组件取真实代理背后的目标类；测试classpath不能偷偷覆盖原控制器或服务。
        var origins=new LinkedHashMap<String,String>();origins.put("launcher",origin(RecoveryRuntimeProbe.class));
        origins.put("controller",origin(AopUtils.getTargetClass(context.getBean(AgentGoalController.class))));
        origins.put("recovery",origin(AopUtils.getTargetClass(context.getBean(AgentGoalRecoveryService.class))));
        origins.put("registry",origin(AopUtils.getTargetClass(context.getBean(AgentTaskRegistryService.class))));
        origins.put("source",origin(AopUtils.getTargetClass(context.getBean(AgentConversationSourceService.class))));
        origins.put("repository",origin(AgentGoalRecoveryRepository.class));record.put("core_origins",origins);
        var pool=context.getBean(DataSource.class).unwrap(HikariDataSource.class);
        var environment=context.getEnvironment();var configuration=new LinkedHashMap<String,Object>();
        configuration.put("pool_max",pool.getMaximumPoolSize());configuration.put("pool_min",pool.getMinimumIdle());
        configuration.put("goal_enabled",environment.getProperty("agent.goal-recovery.enabled",Boolean.class));
        configuration.put("task_enabled",environment.getProperty("agent.task-lifecycle.enabled",Boolean.class));
        configuration.put("reconcile_enabled",environment.getProperty("agent.task-lifecycle.reconcile-enabled",Boolean.class));
        configuration.put("agent_url",environment.getProperty("agent.service.base-url"));
        // 实际路由也要落在原处理器，不能只用接口类存在冒充HTTP路径未被替换。
        var mapping=context.getBean(RequestMappingHandlerMapping.class);var handlers=new ArrayList<String>();
        mapping.getHandlerMethods().forEach((info,handler)->{
            if(info.getPatternValues().stream().anyMatch(p->p.endsWith("/goal-recoveries"))
                    &&info.getMethodsCondition().getMethods().contains(org.springframework.web.bind.annotation.RequestMethod.POST))
                handlers.add(handler.getBeanType().getName()+"#"+handler.getMethod().getName());
        });
        if(handlers.size()!=1)throw new IllegalStateException("恢复受理实际处理器不唯一");
        configuration.put("handler",handlers.get(0));record.put("configuration",configuration);
        // 原数据源同连接读取真实版本/隔离/持久化，不记录账号、JWT、密码或SQL正文。
        try(var connection=pool.getConnection();var statement=connection.createStatement();
            var rows=statement.executeQuery("SELECT VERSION(),@@innodb_flush_log_at_trx_commit,@@sync_binlog,@@log_bin")) {
            if(!rows.next())throw new IllegalStateException("实际数据库身份缺失");
            record.put("database",Map.of("version",rows.getString(1),"flush",rows.getInt(2),"sync_binlog",rows.getInt(3),
                "log_bin",rows.getInt(4),"catalog",connection.getCatalog(),"isolation",connection.getTransactionIsolation()));
        }
        var target=Path.of(System.getenv("AG06_RECOVERY_RUNTIME_RECORD"));
        var temporary=Path.of(target.toString()+".tmp");
        // 完整写入后原子发布，避免健康检查已就绪时读到尚未写完的JSON；不覆盖旧证据。
        Files.writeString(temporary,
            new ObjectMapper().writeValueAsString(record),StandardOpenOption.CREATE_NEW);
        Files.move(temporary,target,StandardCopyOption.ATOMIC_MOVE);
    }

    /** 返回实际类保护域来源，转换为真实文件系统绝对路径，拒绝无来源的未知定义。 */
    private static String origin(Class<?> type) throws Exception {
        var source=type.getProtectionDomain().getCodeSource();
        if(source==null)throw new IllegalStateException("核心类缺实际来源");
        return Path.of(source.getLocation().toURI()).toRealPath().toString();
    }
}
