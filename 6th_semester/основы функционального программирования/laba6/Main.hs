module Main where


import System.IO (hSetBuffering, BufferMode(NoBuffering), stdout, isEOF)
import Cipher
import CipherIO (processFile)


runVigenere :: CipherMode -> IO ()


runVigenere mode = do
  putStr "Key (letters only): "
  key <- getLine
  case validateKey key of
    Left err -> putStrLn ("Key error: " ++ err)
    Right () -> do
      putStr "Input file:  "
      inPath  <- getLine
      putStr "Output file: "
      outPath <- getLine
      result <- processFile mode key inPath outPath
      case result of
        Left err -> putStrLn ("Error: " ++ err)
        Right () -> putStrLn ("Done. Result written to " ++ outPath)

runSubstitution :: CipherMode -> IO ()
runSubstitution mode = do
  putStr "Alphabet FROM: "
  fromA <- getLine
  putStr "Alphabet TO:   "
  toA   <- getLine
  case makeTable fromA toA of
    Left err -> putStrLn ("Table error: " ++ err)
    Right table -> do
      let table' = if mode == Encrypt then table else invertTable table
      putStr "Text: "
      text <- getLine
      putStrLn ("Result: " ++ substitutionEncrypt table' text)


menuLoop :: IO ()
menuLoop = do
  putStrLn ""
  putStrLn "=== Cipher menu ==="
  putStrLn "1. Vigenere encrypt (file)"
  putStrLn "2. Vigenere decrypt (file)"
  putStrLn "3. Substitution encrypt (text)"
  putStrLn "4. Substitution decrypt (text)"
  putStrLn "5. Exit"
  putStr   "Choose: "
  eof <- isEOF
  if eof
    then putStrLn "\nBye."
    else do
      choice <- getLine
      case choice of
        "1" -> runVigenere Encrypt          >> menuLoop
        "2" -> runVigenere Decrypt          >> menuLoop
        "3" -> runSubstitution Encrypt      >> menuLoop
        "4" -> runSubstitution Decrypt      >> menuLoop
        "5" -> putStrLn "Bye."
        _   -> putStrLn "Invalid choice." >> menuLoop


main :: IO ()
main = do
  hSetBuffering stdout NoBuffering
-- Отключаем буферизацию вывода, чтобы приглашения putStr без \n
--   показывались до ввода пользователя.
  putStrLn "=== Vigenere / Substitution cipher ==="
  menuLoop



-- Key (letters only): LEMON
-- Input file:  examples/vigenere_plain_1.txt
-- Output file: examples/vigenere_encrypted_1.txt


-- Choose: 3
-- Alphabet FROM: abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ
-- Alphabet TO:   bcdefghijklmnopqrstuvwxyzaBCDEFGHIJKLMNOPQRSTUVWXYZA
-- Text: abc xyz ABC XYZ
-- Result: bcd yza BCD YZA

-- Choose: 4
-- Alphabet FROM: abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ
-- Alphabet TO:   bcdefghijklmnopqrstuvwxyzaBCDEFGHIJKLMNOPQRSTUVWXYZA
-- Text: bcd yza BCD YZA
-- Result: abc xyz ABC XYZ