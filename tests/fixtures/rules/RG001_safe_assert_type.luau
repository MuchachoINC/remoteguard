local ReplicatedStorage = game:GetService("ReplicatedStorage")
local EmoteRemote = ReplicatedStorage.Remotes.PlayEmote
local cooldowns = {}
local emotes = { wave = "rbxassetid://1", dance = "rbxassetid://2" }

EmoteRemote.OnServerEvent:Connect(function(player: Player, emote: string)
	assert(type(emote) == "string", "emote must be a string")
	if cooldowns[player] and os.clock() - cooldowns[player] < 2 then
		return
	end
	cooldowns[player] = os.clock()
	local key = emote:lower()
	print(player.Name, emotes[key])
end)
