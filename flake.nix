{
  description = "Topaz: a tool for making ranking videos and texts";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs = { self, nixpkgs }:
    let
      systems = [
          "x86_64-linux"
          "aarch64-linux"
          "x86_64-darwin"
          "aarch64-darwin"
      ];
      forAllSystems = nixpkgs.lib.genAttrs systems;
    in
    {
      packages = forAllSystems (system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
          python = pkgs.python3.withPackages (ps: with ps; [
            numpy
            librosa
          ]);
          runtimeTools = pkgs.lib.makeBinPath ([
            pkgs.ffmpeg
            pkgs.yt-dlp
          ] ++ pkgs.lib.optionals pkgs.stdenv.hostPlatform.isLinux [
            pkgs.wl-clipboard
            pkgs.xclip
            pkgs.xsel
          ]);
        in
        {
          default = pkgs.stdenv.mkDerivation {
            pname = "topaz";
            version = "0.2.0";
            src = self;

            buildInputs = [ pkgs.makeWrapper ];

            installPhase = ''
              runHook preInstall

              mkdir -p $out/lib/topaz
              cp -r src/topaz $out/lib/topaz/

              mkdir -p $out/bin
              makeWrapper ${python}/bin/python3 $out/bin/topaz \
                --add-flags "-m topaz" \
                --prefix PYTHONPATH : "$out/lib/topaz" \
                --prefix PATH : "${runtimeTools}"

              runHook postInstall
            '';

            meta = with pkgs.lib; {
              description = "a tool for making ranking videos and texts";
              mainProgram = "topaz";
            };
          };
        }
      );

      devShells = forAllSystems (system:
        let pkgs = nixpkgs.legacyPackages.${system};
        in {
          default = pkgs.mkShell {
            packages = [
              (pkgs.python3.withPackages (ps: with ps; [
                pytest
                numpy
                librosa
                pandas
                scipy
                ipython
                jupyter
                notebook
              ]))
              pkgs.ffmpeg
              pkgs.yt-dlp
            ] ++ pkgs.lib.optionals pkgs.stdenv.hostPlatform.isLinux [
              pkgs.wl-clipboard
            ];

            shellHook = ''
              export PYTHONPATH="$PWD/src''${PYTHONPATH:+:$PYTHONPATH}"
              echo "$(which python)"
              echo "Topaz env"
            '';
          };
        }
      );
    };
}
