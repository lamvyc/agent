# Docker 常用命令速查（80/20 法则）

> 适用环境：macOS + Homebrew + Colima
> 核心原则：掌握 20% 的命令，解决 80% 的日常开发问题。

## 一、核心概念

Docker是一种软件部署技术，**利用容器化技术为应用程序封装独立的运行环境**。每个运行环境即为一个**容器**，承载容器运行的计算机称为**宿主机**。

> **Docker = 把”应用 + 依赖 + 运行环境”打包成一个标准化容器来运行**

```
Docker CLI（命令行工具）
    ↓
Docker Engine（容器运行引擎）
    ↓
Image（镜像）→ Container（容器）
```

- 镜像**（Image）**：**只读模板**，相当于”程序安装包”（类比：**镜像 ≈ exe / 安装包**），包含：代码 + 依赖 + 环境，
- 容器**（Container）**：，镜像运行后的实例。（类比：**容器 ≈ 正在运行的程序**）
- **Dockerfile**：构建镜像的配置文件。
- **Docker Compose**：管理多个容器的工具。
- **Colima**：在 macOS 上提供 Linux 虚拟机和容器运行环境。

## 二、安装与卸载

### 1. 安装

```
# 安装 Docker CLI、Colima、Compose
brew install docker colima docker-compose

# 配置 Compose 插件
mkdir -p ~/.docker/cli-plugins
ln -sfn "$(brew --prefix)/opt/docker-compose/bin/docker-compose" \
  ~/.docker/cli-plugins/docker-compose

# 启动 Docker 环境
colima start

# 验证安装
docker version
docker compose version
docker run --rm hello-world
```

### 2. 卸载

```
# 停止运行环境
colima stop

# 卸载软件
brew uninstall docker colima docker-compose

# 可选：删除 Colima 虚拟机及容器数据
# 卸载前执行 colima delete
```

注意：`colima delete` 会删除对应虚拟机中的容器、镜像和数据卷，重要数据应提前备份。

## 三、日常常用命令

```markdown
docker rmi nginx:stable
#          └─┬─┘ └──┬─┘
#          镜像名  标签

# 不写标签名
docker pull nginx
等价于 docker pull nginx:latest，默认拉取 latest（最新版）标签。

⚠️ 注意：docker rmi 删除镜像；删除容器用 docker rm（没有 i）。

# docker images
REPOSITORY   TAG       IMAGE ID       CREATED        SIZE
nginx        stable    a8b8b8b8b8b8   2 weeks ago    187MB
ubuntu       22.04     3c3c3c3c3c3c   3 weeks ago    77.8MB
redis        latest    5d5d5d5d5d5d   5 days ago     138MB

# 使用镜像ID删除容器
docker rmi a8b8b8b8b8b8
```

### 1. 容器管理（最高频）

```
docker ps                   # 查看运行中的容器
docker ps -a                # 查看所有容器（包含已停止的容器）
docker start nginx          # 启动容器
docker stop nginx           # 停止容器
docker restart nginx        # 重启容器
docker rm nginx             # 删除已停止的容器
docker logs -f nginx        # 实时查看日志
docker exec -it nginx sh    # 进入运行中的容器
docker stats                # 查看资源占用
```

### 2. 镜像管理

```
docker images               # 查看本地镜像
docker pull nginx:stable    # 拉取镜像
docker rmi nginx:stable     # 按 名字:标签 删除
docker rmi a8b8b8b8b8b8     # 按 镜像 ID 删除
docker build -t myapp .     # 根据 Dockerfile 构建镜像
```

### 3. 创建并运行容器

以安装 MySQL 为例，这是 `docker run` 最典型的用法：

```
docker run -d \
  --name mysql \
  -p 3307:3306 \
  -e TZ=Asia/Shanghai \
  -e MYSQL_ROOT_PASSWORD=123 \
  mysql:8.0
```

一条命令做了三件事：**搜索并下载镜像 → 创建容器 → 后台启动**。执行完用 `docker ps` 验证，能看到 `mysql` 且 STATUS 为 `Up`、PORTS 显示 `3307->3306/tcp`，就说明已经跑起来了。

#### 参数速查

| 参数        | 作用                                              | 常用写法               |
| ----------- | ------------------------------------------------- | ---------------------- |
| `docker run`| 创建并运行一个容器（= create + start）             | `docker run ...`       |
| `-d`        | 让容器以后台进程运行，不加会占住当前终端           | `-d`                   |
| `--name`    | 给容器起名字，全局唯一，后续 stop/logs 都用它      | `--name mysql`         |
| `-p`        | 端口映射 `宿主机端口:容器内端口`                   | `-p 3307:3306`         |
| `-v`        | 挂载目录或数据卷                                   | `-v mysql_data:/var/lib/mysql` |
| `-e`        | 设置环境变量 `-e KEY=VALUE`                        | `-e TZ=Asia/Shanghai`  |
| `--restart` | 自动重启策略                                       | `--restart unless-stopped` |
| `--rm`      | 停止后自动删除容器（适合一次性临时容器）           | `--rm`                 |
| `镜像:tag`  | 镜像名与版本号，决定下载什么、运行什么             | `mysql:8.0`            |

#### 关键点

**`-p 3307:3306` —— 端口映射**

- 容器是隔离环境，外界不可直接访问。把宿主机端口映射到容器内端口后，访问宿主机指定端口就等于访问容器内端口。
- 容器内端口由容器内的进程决定：MySQL 默认监听 3306，所以**冒号右边固定是 3306**；冒号左边的宿主机端口可以任意指定。
- 这里写 3307 而不是 3306，是因为宿主机 3306 常被本机安装的 MySQL 占用，换个端口避免冲突。
- 格式：`-p 宿主机端口:容器内端口`。连接时用宿主机端口，例如 `mysql -h 127.0.0.1 -P 3307 -u root -p`。

**`-e KEY=VALUE` —— 环境变量**

- KEY 和 VALUE 都由容器内的进程（镜像）决定，不是 Docker 规定的。
- `TZ=Asia/Shanghai` 设置容器时区，避免日志和数据库时间差 8 小时；`MYSQL_ROOT_PASSWORD=123` 设置 MySQL root 初始密码。
- `MYSQL_ROOT_PASSWORD` 是 MySQL 官方镜像定义的关键变量，**首次启动必须给**，否则容器会初始化失败并直接退出（示例密码仅用于本地练习，线上不要用弱密码）。

**`mysql:8.0` —— 镜像名与版本**

- 格式 `REPOSITORY:TAG`：`REPOSITORY` 可理解为镜像名，`TAG` 是版本号。
- 不写 TAG 时默认最新版 `latest`，版本不确定，不建议依赖。
- 本地已有该镜像时 `docker run` 直接复用，不会重复下载；换成别的 tag（如 `mysql:8.4`）才会重新拉取，并额外占一份磁盘。

**`--name` —— 名字全局唯一**

- 重名会报 `Conflict. The container name "/mysql" is already in use`。已停止的容器同样占着这个名字，需要先 `docker rm`，或换个名字。

#### 两个常用搭配

```
# 数据持久化：删容器不丢库，数据落在名为 mysql_data 的数据卷里
docker run -d --name mysql \
  -p 3307:3306 \
  -e MYSQL_ROOT_PASSWORD=123 \
  -v mysql_data:/var/lib/mysql \
  --restart unless-stopped \
  mysql:8.0

# 一次性临时容器：退出后自动删除，不留垃圾
docker run --rm -it alpine sh
```

`--restart` 常用三档：`no`（默认，不自动重启）、`unless-stopped`（除手动 stop 外总自动重启，日常推荐）、`always`（总是重启）。

写在容器可写层里的数据会随容器删除。如果镜像为某个目录声明了 `VOLUME`，且启动时没有为该目录指定挂载来源，Docker 会自动创建匿名卷。普通 `docker rm` 会保留匿名卷，重建时可以显式挂回旧卷，继续使用原数据。

### 4. 数据卷与挂载

#### 核心概念

**数据卷（Volume）是 Docker 提供的数据持久化机制，让容器中的重要数据独立于容器生命周期存在。**

解决的问题：

- 容器删除或重建后，容器自身文件系统中的数据可能丢失。
- 数据库、日志、上传文件等业务数据不能随着容器一起消失。
- 需要让数据在不同容器之间共享或持续使用。

**一句话记忆：容器负责运行应用，数据卷负责保存数据。**

#### 为什么需要数据卷？

以 MySQL 为例：

```markdown
# 以 MySQL 为例：
docker run -d \
  --name mysql \
  -e MYSQL_ROOT_PASSWORD=123456 \
  mysql:8
 
# MySQL 默认将数据库文件存储在容器内部的：
/var/lib/mysql

# 如果没有配置持久化存储：
docker rm -f mysql

# 删除容器后，容器可写层中的数据也会被删除。
# 重新创建容器时，原来的数据不会自动恢复。
# 因此，需要将 MySQL 的数据目录挂载到容器生命周期之外的存储位置。
```

#### 数据卷的工作原理

##### 核心结构

```
             Docker 宿主机
        ┌─────────────────────┐
        │                     │
        │    数据卷 Volume     │
        │    mysql-data       │
        │         ▲           │
        │         │           │
        └─────────┼───────────┘
                  │ 挂载
                  ▼
        ┌─────────────────────┐
        │    MySQL 容器        │
        │                     │
        │  /var/lib/mysql     │
        │                     │
        │  MySQL 数据文件      │
        └─────────────────────┘
        
这里有两个重要概念：
- 宿主机（Host）：运行 Docker 的机器。
- 容器（Container）：运行 MySQL 的隔离环境。
```

##### 数据流转过程

1. 创建 Docker 数据卷。
2. 将数据卷挂载到容器内部指定目录。
3. 应用向容器内目录写入数据。
4. 数据实际保存在挂载的数据卷中。
5. 删除容器，数据卷仍然保留。
6. 创建新容器，重新挂载原来的数据卷。
7. 新容器可以继续访问之前的数据。

**核心原理：数据存储位置与容器生命周期解耦。**

#### 数据卷的挂载时机与自动创建

##### 挂载必须在创建容器时配置

```bash
Docker 的 Volume 挂载关系属于容器创建配置。
创建容器时：

docker run -d \
  --name mysql \
  -v mysql-data:/var/lib/mysql \
  mysql:8
  
其中：
- `mysql-data`：数据卷名称。
- `/var/lib/mysql`：容器内部挂载目录。
- `-v`：配置数据卷挂载。

容器创建完成后，这个挂载关系就已经确定。
```

**已经创建好的容器，不能通过 Docker 常规命令直接追加新的 Volume 挂载配置。**

##### 数据卷不存在时会自动创建

~~~bash
# 例如，没有提前执行：
docker volume create mysql-data

# 直接执行：
docker run -d \
  --name mysql \
  -v mysql-data:/var/lib/mysql \
  mysql:8

# Docker 会自动检查数据卷：
```text
执行 docker run
      ↓
检查 mysql-data 是否存在
      ↓
  ┌───────────────┐
  │               │
  存在           不存在
  │               │
  ▼               ▼
直接使用       自动创建
  │               │
  └───────┬───────┘
          ↓
    挂载到容器目录
          ↓
       启动容器
```

# 因此：
```bash
docker volume create mysql-data
```

这一步不是必须的。
提前创建的好处是可以主动管理数据卷。
~~~

##### 已有容器如何补充数据卷？

```bash
# 假设先创建了一个没有挂载数据卷的容器：
docker run -d --name mysql mysql:8

# 后来发现忘记挂载数据卷。
# 不能直接给这个已有容器追加 Volume 挂载配置。
# 正确处理方式：

已有容器（没有挂载数据卷）
          ↓
确认需要保留的数据
          ↓
备份或迁移原有数据
          ↓
停止并删除旧容器
          ↓
重新创建容器
          ↓
创建时配置 -v
          ↓
新容器挂载数据卷

# 例如：
docker rm -f mysql
docker run -d \
  --name mysql \
  -v mysql-data:/var/lib/mysql \
  -e MYSQL_ROOT_PASSWORD=123456 \
  mysql:8
```

注意：如果旧容器中已经存在重要数据，不能直接删除。必须先备份或迁移，再重新创建容器。

##### docker cp 不等于数据卷挂载

已经创建好的容器虽然不能直接追加 Volume 挂载配置，但仍然可以通过其他方式传输文件。

例如，使用 `docker cp`：

```bash
# 从宿主机复制文件到容器
docker cp ./test.txt mysql:/tmp/test.txt

# 从容器复制文件到宿主机
docker cp mysql:/tmp/test.txt ./test.txt
```

两者的本质区别：

| 对比                   | docker cp            | Volume 挂载                |
| ---------------------- | -------------------- | -------------------------- |
| 本质                   | 文件复制             | 存储挂载                   |
| 数据同步               | 不会持续同步         | 通过挂载目录访问同一份存储 |
| 是否需要创建容器时配置 | 不需要               | 需要                       |
| 是否能给已有容器使用   | 可以                 | 不能直接追加               |
| 主要用途               | 文件传输、备份、迁移 | 数据持久化、共享           |

**注意：**

`docker cp` 只是将文件复制到容器文件系统中，并没有建立宿主机目录与容器目录之间的挂载关系。

所以：

- `docker cp` 适合文件传输。
- Volume 适合长期数据持久化。
- 两者不能混为一谈。

#### 两种常见挂载方式

##### Volume（Docker 管理的数据卷）

由 Docker 创建和管理，不需要自己指定宿主机实际存储路径。

**创建数据卷**

```markdown
# 创建数据卷
docker volume create mysql-data

# 查看数据卷
docker volume ls

# 查看数据卷详情
docker volume inspect mysql-data
```

**启动 MySQL 并挂载数据卷**

```markdown
docker run -d \
  --name mysql \
  -e MYSQL_ROOT_PASSWORD=123456 \
  -v mysql-data:/var/lib/mysql \
  mysql:8
  
# 挂载语法：
-v 数据卷名称:容器内路径

# 参数解释：
- `mysql-data`：Docker 数据卷名称。
- `/var/lib/mysql`：容器内部 MySQL 数据存储目录。
```

**删除容器后重新挂载**

```
docker rm -f mysql
```

重新创建：

```
docker run -d \
  --name mysql \
  -e MYSQL_ROOT_PASSWORD=123456 \
  -v mysql-data:/var/lib/mysql \
  mysql:8
```

只要数据卷没有被删除，之前的数据就可以继续使用。

##### Bind Mount（绑定挂载）

直接将宿主机指定目录挂载到容器内部。

```markdown
# 示例
docker run -d \
  --name nginx \
  -v ~/docker/nginx:/usr/share/nginx/html \
  nginx
  
# 挂载语法：
-v 宿主机目录:容器内路径

# 目录映射关系：
宿主机：
~/docker/nginx
       │
       │ 绑定挂载
       ▼
Nginx 容器：
/usr/share/nginx/html

# 效果：
- 修改宿主机 HTML 文件。
- 容器内对应文件同步变化。
- Nginx 可以直接读取修改后的文件。

**典型用途：代码映射、配置文件挂载、开发环境调试。**
```

#### Volume 与 Bind Mount 的区别

| 对比维度 | Volume                  | Bind Mount         |
| -------- | ----------------------- | ------------------ |
| 数据位置 | Docker 管理             | 用户指定宿主机目录 |
| 创建方式 | Docker 创建或自动创建   | 指定宿主机路径     |
| 管理方式 | Docker 统一管理         | 用户自行管理       |
| 常见用途 | MySQL、Redis 数据持久化 | 代码映射、配置文件 |
| 路径控制 | 不需要关心实际存储路径  | 需要指定宿主机路径 |

记忆：

- Volume：Docker 帮你管理数据。
- Bind Mount：自己指定宿主机目录，Docker 帮你挂载。

#### 常用命令

| 命令                    | 作用                       |
| ----------------------- | -------------------------- |
| `docker volume create`  | 创建数据卷                 |
| `docker volume ls`      | 查看数据卷                 |
| `docker volume inspect` | 查看数据卷详情             |
| `docker volume rm`      | 删除指定数据卷             |
| `docker volume prune`   | 清理未使用的数据卷         |
| `docker cp`             | 在宿主机与容器之间复制文件 |

#### 容器与数据卷的删除区别

```markdown
# 只删除容器：
docker rm -f mysql

# 删除容器并尝试删除其关联的匿名数据卷：
docker rm -fv mysql

# 清理未使用的数据卷：
docker volume prune

# 注意：
- 普通命名数据卷不会因为删除容器而自动删除。
- `docker rm -v` 主要处理关联的匿名数据卷，不会自动删除命名数据卷。
- `docker volume prune` 会清理未使用的数据卷，执行前要确认数据是否还需要。
- `docker compose down -v` 会删除 Compose 项目声明的命名卷和匿名卷，使用时需要谨慎。
```

#### 动手实践：MySQL 数据持久化

```markdown
# 第一步：创建数据卷
docker volume create mysql-data

# 第二步：启动 MySQL
docker run -d \
  --name mysql \
  -e MYSQL_ROOT_PASSWORD=123456 \
  -v mysql-data:/var/lib/mysql \
  mysql:8

# 第三步：进入 MySQL
docker exec -it mysql mysql -uroot -p

- 创建测试数据库：
CREATE DATABASE test;
USE test;
CREATE TABLE user (
  id INT,
  name VARCHAR(50)
);
INSERT INTO user VALUES (1, 'Tom');

# 第四步：删除容器
docker rm -f mysql

# 第五步：重新创建 MySQL
docker run -d \
  --name mysql \
  -e MYSQL_ROOT_PASSWORD=123456 \
  -v mysql-data:/var/lib/mysql \
  mysql:8

# 第六步：验证数据
docker exec -it mysql mysql -uroot -p -e 'SHOW DATABASES;

如果能看到之前创建的 `test` 数据库，说明数据持久化成功。
```

#### 常见应用场景

| 应用     | 容器内目录示例          | 挂载目的       |
| -------- | ----------------------- | -------------- |
| MySQL    | `/var/lib/mysql`        | 保存数据库文件 |
| Redis    | `/data`                 | 保存持久化文件 |
| Nginx    | `/usr/share/nginx/html` | 映射网站文件   |
| Nginx    | `/etc/nginx/conf.d`     | 挂载配置文件   |
| 应用服务 | 自定义日志目录          | 保存应用日志   |

注意：具体目录取决于镜像及应用配置，使用前应确认镜像的数据目录。

#### 常见误区

1. **删除容器不等于删除数据卷。** 普通命名数据卷默认独立于容器存在。
2. **挂载目录不等于备份。** 数据卷仍可能因误操作、磁盘故障等原因丢失，需要额外备份。
3. **多个容器可以挂载同一个数据卷。** 但并不意味着应用可以安全地并发读写，仍需考虑数据一致性。
4. **Bind Mount 和 Volume 不是一回事。** 前者映射宿主机指定路径，后者由 Docker 管理。
5. **容器重建后必须重新挂载原来的数据卷。** 不会自动关联到新容器。

**最终记忆锚点：**

- 是什么：Docker 的数据持久化机制。
- 为什么：解决容器删除后数据丢失的问题。
- 怎么实现：将宿主机存储挂载到容器内部。
- 两种方式：Volume、Bind Mount。
- 核心价值：数据与容器生命周期解耦。

补充 `--mount` 写法对照压缩重复命令与说明增加权限与覆盖风险提示

### 5. Docker Compose（多容器项目）

```
docker compose up -d         # 后台启动服务
docker compose down          # 停止并删除项目容器和网络
docker compose ps            # 查看服务状态
docker compose logs -f       # 实时查看日志
docker compose restart      # 重启服务
docker compose up -d --build # 重新构建并启动

注意：docker compose down 默认不会删除命名数据卷；加 -v 才会删除 Compose 管理的数据卷。
```

### 6. 排查与清理

```
docker inspect nginx        # 查看容器详细配置
docker port nginx           # 查看端口映射
docker system df            # 查看磁盘占用
docker system prune         # 清理未使用的资源
docker image prune -a       # 清理未被容器使用的镜像
```

注意：清理命令可能删除后续还需要的资源，谨慎执行。

## 四、Colima 常用命令（macOS）

```
colima status               # 查看运行状态
colima start                # 启动虚拟机
colima stop                 # 停止虚拟机
colima restart              # 重启虚拟机
colima ssh                  # 进入虚拟机
colima list                 # 查看实例
```

## 五、版本查看与升级

```
# 查看版本
docker version              # Docker 客户端和服务端
docker compose version      # Compose 版本
colima version              # Colima 版本

# 更新软件
brew update                 # 更新 Homebrew 软件索引
brew upgrade docker         # 更新 Docker CLI
brew upgrade docker-compose # 更新 Compose
brew upgrade colima         # 更新 Colima
colima update               # 更新 Colima 虚拟机内的运行环境
```

### Docker 需要像 Node.js 一样管理版本吗？

**通常不需要。**

| 对比     | Node.js        | Docker            |
| -------- | -------------- | ----------------- |
| 版本工具 | fnm / nvm      | 通常使用 Homebrew |
| 切换频率 | 较高           | 较低              |
| 项目隔离 | 切换 Node 版本 | 固定镜像版本      |
| 推荐方式 | fnm            | Homebrew + Colima |

Docker 的重点是**管理镜像版本**，而不是频繁切换 Docker Engine 版本。

```
docker pull node:22
docker pull mysql:8.0
docker pull redis:7.4
```

不同版本的应用环境可以通过不同镜像隔离。

## 六、场景速查

| 实际场景           | 命令                                                |
| ------------------ | --------------------------------------------------- |
| Docker 无法连接    | `colima status`                                     |
| 查看运行中的服务   | `docker ps`                                         |
| 启动已有容器       | `docker start <name>`                               |
| 查看报错日志       | `docker logs -f <name>`                             |
| 进入容器排查       | `docker exec -it <name> sh`                         |
| 本地启动 Nginx     | `docker run -d -p 8088:80 nginx`                    |
| 数据/配置要持久化  | `-v 卷名:容器内目录`（创建容器时加）                |
| 容器删了数据还在吗 | `docker volume ls`、`docker volume inspect <卷名>`  |
| 构建前端项目镜像   | `docker build -t myapp .`                           |
| 启动整个项目       | `docker compose up -d`                              |
| 停止整个项目       | `docker compose down`                               |
| 查看磁盘占用       | `docker system df`                                  |

## 七、记忆索引

```
Docker
├── 安装       brew install
├── 环境       colima start / stop
├── 镜像       images / pull / build / rmi
├── 容器       ps / run / start / stop / rm
├── 数据       -v 卷名:容器目录 / volume ls / inspect
├── 调试       logs / exec / inspect / stats
├── 编排       compose up / down / logs
├── 清理       system df / prune
└── 版本       docker version / brew upgrade
```

**学习优先级：**

1. **必会**：`ps`、`run`、`-v` 挂载、`start`、`stop`、`logs`、`exec`
2. **项目开发**：`build`、`pull`、`volume ls`、`compose up/down`
3. **按需查询**：`inspect`、`stats`、`prune`、`colima update`

> 核心记忆：镜像负责打包环境，容器负责运行应用，数据卷负责把数据和配置留在容器外，Compose 负责管理多个服务，Colima 负责在 macOS 上提供容器运行环境。

补充真实开发场景流程修正安装卸载命令说明增加数据卷和端口排查
