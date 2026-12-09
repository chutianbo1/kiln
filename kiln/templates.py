"""kiln new 用的语言模板。每个都是能直接编译跑起来的最小程序。"""

C_MAIN = """#include <stdio.h>

/* __NAME__ 的入口。Kiln 直接编成机器码，deb 里没有解释器这一层。 */
int main(int argc, char **argv) {
    (void)argc;
    (void)argv;
    printf("Hello from __NAME__!\\n");
    return 0;
}
"""

CPP_MAIN = """#include <iostream>

// __NAME__ 的入口，C++17。
int main() {
    std::cout << "Hello from __NAME__!" << std::endl;
    return 0;
}
"""

GO_MAIN = """package main

import "fmt"

// __NAME__ 的入口。静态链接，一个文件，扔哪都能跑。
func main() {
\tfmt.Println("Hello from __NAME__!")
}
"""

JAVA_MAIN = """// __NAME__ 的入口。打包成 jar，目标机器要有 JRE。
public class Main {
    public static void main(String[] args) {
        System.out.println("Hello from __NAME__!");
    }
}
"""

NODE_MAIN = """// __NAME__ 的入口。目标机器要有 Node.js。
console.log("Hello from __NAME__!");
"""

# kind -> (文件名, 内容)
LANG_TEMPLATES = {
    "c": ("main.c", C_MAIN),
    "cpp": ("main.cpp", CPP_MAIN),
    "go": ("main.go", GO_MAIN),
    "java": ("Main.java", JAVA_MAIN),
    "node": ("main.js", NODE_MAIN),
}
