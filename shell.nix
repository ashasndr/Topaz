{ pkgs ? import <nixpkgs> { } }:

pkgs.mkShell {
  packages = [
    (pkgs.python3.withPackages (ps: with ps; [
        pytest
        numpy
        librosa
        pandas
        scipy
        # might not be needed, but i might as well include it
        ipython
        jupyter
        notebook
    ]))
    # tools topaz shells out to
    pkgs.wl-clipboard
    pkgs.ffmpeg
  ];

  shellHook = ''
    export PYTHONPATH="$PWD/src''${PYTHONPATH:+:$PYTHONPATH}"
    echo "$(which python)"
    echo "Topaz env"
  '';
}
