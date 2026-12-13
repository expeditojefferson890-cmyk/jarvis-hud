param(
    [ValidateSet("testes", "lint", "cobertura", "doctor", "backup", "tudo")]
    [string]$Tarefa = "tudo"
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Invocar-Python {
    param([string[]]$Argumentos)
    & python @Argumentos
    if ($LASTEXITCODE -ne 0) {
        throw "Falhou: python $($Argumentos -join ' ')"
    }
}

switch ($Tarefa) {
    "lint" {
        Invocar-Python @("-m", "ruff", "check", ".")
        Invocar-Python @("-m", "pyflakes", "jarvis", "tests", "hud_jarvis.py",
            "noticias.py", "doctor.py", "backup.py", "meu_projeto_ia 02")
    }
    "testes" {
        Invocar-Python @("-m", "unittest", "discover", "-s", "tests", "-v")
    }
    "cobertura" {
        Invocar-Python @("-m", "coverage", "run", "--source=jarvis",
            "-m", "unittest", "discover", "-s", "tests")
        Invocar-Python @("-m", "coverage", "report")
    }
    "doctor" {
        Invocar-Python @("doctor.py")
    }
    "backup" {
        Invocar-Python @("backup.py")
    }
    "tudo" {
        Invocar-Python @("-m", "ruff", "check", ".")
        Invocar-Python @("-m", "pyflakes", "jarvis", "tests", "hud_jarvis.py",
            "noticias.py", "doctor.py", "backup.py", "meu_projeto_ia 02")
        Invocar-Python @("-m", "coverage", "run", "--source=jarvis",
            "-m", "unittest", "discover", "-s", "tests")
        Invocar-Python @("-m", "coverage", "report")
    }
}
