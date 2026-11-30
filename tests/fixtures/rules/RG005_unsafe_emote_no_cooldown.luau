local ReplicatedStorage = game:GetService("ReplicatedStorage")
local EmoteRemote = ReplicatedStorage.Remotes.PlayEmote
local emotes = { wave = "rbxassetid://1", dance = "rbxassetid://2" }

EmoteRemote.OnServerEvent:Connect(function(player, emote)
	if type(emote) ~= "string" then
		return
	end
	local animId = emotes[emote]
	if animId then
		print(player.Name, "plays", animId)
	end
end)
