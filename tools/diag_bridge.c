#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <errno.h>
#include <poll.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <signal.h>

#define DEFAULT_PORT 7000
#define DEFAULT_DEV  "/dev/wwan0qcdm0"
#define BUF_SIZE     16384

int main(int argc, char **argv) {
    const char *dev_path = (argc > 1) ? argv[1] : DEFAULT_DEV;
    int port = (argc > 2) ? atoi(argv[2]) : DEFAULT_PORT;

    signal(SIGPIPE, SIG_IGN);

    int diag_fd = open(dev_path, O_RDWR);
    if (diag_fd < 0) {
        perror("Failed to open DIAG device");
        return 1;
    }
    printf("[diag_bridge] Opened %s (fd=%d)\n", dev_path, diag_fd);

    int server_fd = socket(AF_INET, SOCK_STREAM, 0);
    if (server_fd < 0) {
        perror("Failed to create socket");
        close(diag_fd);
        return 1;
    }

    int opt = 1;
    setsockopt(server_fd, SOL_SOCKET, SO_REUSEADDR, &opt, sizeof(opt));

    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = INADDR_ANY;
    addr.sin_port = htons(port);

    if (bind(server_fd, (struct sockaddr *)&addr, sizeof(addr)) < 0) {
        perror("Failed to bind socket");
        close(server_fd);
        close(diag_fd);
        return 1;
    }

    if (listen(server_fd, 1) < 0) {
        perror("Failed to listen on socket");
        close(server_fd);
        close(diag_fd);
        return 1;
    }

    printf("[diag_bridge] Listening on 0.0.0.0:%d, bridging to %s\n", port, dev_path);
    fflush(stdout);

    while (1) {
        struct sockaddr_in client_addr;
        socklen_t client_len = sizeof(client_addr);
        int client_fd = accept(server_fd, (struct sockaddr *)&client_addr, &client_len);
        if (client_fd < 0) {
            if (errno == EINTR) continue;
            perror("accept error");
            break;
        }

        char ip_str[INET_ADDRSTRLEN];
        inet_ntop(AF_INET, &client_addr.sin_addr, ip_str, sizeof(ip_str));
        printf("[diag_bridge] Client connected from %s:%d\n", ip_str, ntohs(client_addr.sin_port));
        fflush(stdout);

        struct pollfd fds[2];
        fds[0].fd = client_fd;
        fds[0].events = POLLIN;
        fds[1].fd = diag_fd;
        fds[1].events = POLLIN;

        char buf[BUF_SIZE];
        int active = 1;

        while (active) {
            int ret = poll(fds, 2, -1);
            if (ret < 0) {
                if (errno == EINTR) continue;
                break;
            }

            if (fds[0].revents & (POLLERR | POLLHUP | POLLNVAL)) {
                printf("[diag_bridge] Client socket closed\n");
                break;
            }
            if (fds[1].revents & (POLLERR | POLLHUP | POLLNVAL)) {
                printf("[diag_bridge] DIAG device error\n");
                break;
            }

            if (fds[0].revents & POLLIN) {
                ssize_t n = read(client_fd, buf, sizeof(buf));
                if (n <= 0) {
                    printf("[diag_bridge] Client disconnected\n");
                    break;
                }
                ssize_t written = 0;
                while (written < n) {
                    ssize_t w = write(diag_fd, buf + written, n - written);
                    if (w <= 0) {
                        perror("write to DIAG failed");
                        active = 0;
                        break;
                    }
                    written += w;
                }
            }

            if (fds[1].revents & POLLIN) {
                ssize_t n = read(diag_fd, buf, sizeof(buf));
                if (n <= 0) {
                    perror("read from DIAG failed");
                    break;
                }
                ssize_t written = 0;
                while (written < n) {
                    ssize_t w = write(client_fd, buf + written, n - written);
                    if (w <= 0) {
                        printf("[diag_bridge] write to client failed\n");
                        active = 0;
                        break;
                    }
                    written += w;
                }
            }
        }

        close(client_fd);
        printf("[diag_bridge] Waiting for next client connection...\n");
        fflush(stdout);
    }

    close(server_fd);
    close(diag_fd);
    return 0;
}
