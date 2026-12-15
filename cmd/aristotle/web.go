package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"net"
	"net/http"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"strconv"
	"syscall"
	"time"

	"github.com/alex0x12/aristotle/internal/app"
	"github.com/alex0x12/aristotle/internal/persona"
	"github.com/alex0x12/aristotle/internal/web"
)

// checkAddr принимает только localhost, 127.0.0.1 и ::1: ключи управляются из
// интерфейса, и наружу его выставлять нельзя. Круг уже, чем «любой адрес
// петли» (127.0.0.2, ::ffff:127.0.0.1): охранник сервера (web.guard) пускает
// только Host с этими тремя именами, и на любой другой адрес сервер слушал бы,
// но отвечал на каждый запрос 421.
func checkAddr(addr string) (int, error) {
	host, portStr, err := net.SplitHostPort(addr)
	if err != nil {
		return 0, fmt.Errorf("адрес %q: %w", addr, err)
	}
	port, err := strconv.Atoi(portStr)
	if err != nil || port <= 0 || port > 65535 {
		return 0, fmt.Errorf("адрес %q: порт должен быть числом от 1 до 65535", addr)
	}
	switch host {
	case "localhost", "127.0.0.1", "::1":
	default:
		return 0, fmt.Errorf("адрес %q: разрешены только петлевые имена localhost, 127.0.0.1 и ::1", addr)
	}
	return port, nil
}

func runWeb(args []string) int {
	fs := flag.NewFlagSet("web", flag.ContinueOnError)
	addr := fs.String("addr", "127.0.0.1:8337", "адрес: только 127.0.0.1, ::1 или localhost")
	noOpen := fs.Bool("no-open", false, "не открывать браузер")
	root := fs.String("root", defaultRoot, "корень репозитория (persona/ и corpus/)")
	if err := fs.Parse(args); err != nil {
		return 2
	}
	port, err := checkAddr(*addr)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		return 2
	}
	paths, err := app.DefaultPaths()
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		return 1
	}
	// Без персоны беседы не будет — лучше узнать об этом при запуске.
	if _, err := persona.Load(filepath.Join(*root, "persona")); err != nil {
		fmt.Fprintln(os.Stderr, err)
		return 1
	}

	ln, err := net.Listen("tcp", *addr)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		return 1
	}
	// Сигнал отменяет базовый контекст всех запросов раньше, чем начнётся
	// Shutdown: идущий ход видит отмену, дописывает в журнал начало ответа
	// (stop_reason cancelled) и возвращается. Shutdown не отменяет контексты
	// сам — он ждал бы, пока поток ответа не кончится, и упёрся бы в пять секунд.
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	srv := &http.Server{
		Handler: web.New(*root, paths, port).Handler(),
		// Без WriteTimeout: ответ философа идёт потоком минутами.
		ReadHeaderTimeout: 10 * time.Second,
		BaseContext:       func(net.Listener) context.Context { return ctx },
	}
	url := "http://" + *addr + "/"
	fmt.Println("Аристотель:", url, "— Ctrl-C, чтобы остановить")
	if !*noOpen {
		openBrowser(url)
	}

	errc := make(chan error, 1)
	go func() { errc <- srv.Serve(ln) }()
	select {
	case err := <-errc:
		if !errors.Is(err, http.ErrServerClosed) {
			fmt.Fprintln(os.Stderr, err)
			return 1
		}
	case <-ctx.Done():
	}
	// Shutdown ждёт идущие ходы, чтобы журнал дописался; поток ответа держит
	// соединение, поэтому ждём не дольше пяти секунд.
	shutdown, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	srv.Shutdown(shutdown)
	return 0
}

// startOpener запускает программу, открывающую адрес, и не ждёт её; как её
// зовут, знает openBrowser платформы.
func startOpener(name string, arg ...string) {
	cmd := exec.Command(name, arg...)
	if err := cmd.Start(); err != nil {
		fmt.Fprintln(os.Stderr, "браузер не открылся:", err)
		return
	}
	go cmd.Wait() // дождаться в фоне, чтобы не оставить зомби
}
